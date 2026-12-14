package com.djmixer.app

import android.media.AudioFormat
import android.media.MediaCodec
import android.media.MediaCodecInfo
import android.media.MediaExtractor
import android.media.MediaFormat
import android.media.MediaMuxer
import android.util.Log
import java.io.File
import java.io.FileOutputStream
import java.io.RandomAccessFile
import java.nio.ByteBuffer
import java.nio.ByteOrder

/**
 * Android's own audio codecs for the Python engine (no FFmpeg on the phone).
 *  decode(in, outWav)              any song file (m4a, webm/opus, mp3, wav...) -> 16-bit PCM WAV
 *  encodeAac(wav, outM4a, bitrate) finished mix (16-bit WAV) -> AAC .m4a
 * Called from Python through Chaquopy: jclass("com.djmixer.app.AudioBridge").decode(...)
 */
object AudioBridge {
    private const val TAG = "AudioBridge"
    private const val TIMEOUT = 10_000L

    @JvmStatic
    fun decode(inPath: String, outWav: String): Boolean {
        val ex = MediaExtractor()
        var codec: MediaCodec? = null
        try {
            ex.setDataSource(inPath)
            var track = -1
            for (i in 0 until ex.trackCount) {
                val mime = ex.getTrackFormat(i).getString(MediaFormat.KEY_MIME) ?: ""
                if (mime.startsWith("audio/")) { track = i; break }
            }
            if (track < 0) return false
            ex.selectTrack(track)
            val fmt = ex.getTrackFormat(track)
            val mime = fmt.getString(MediaFormat.KEY_MIME)!!
            var rate = fmt.getInteger(MediaFormat.KEY_SAMPLE_RATE)
            var ch = fmt.getInteger(MediaFormat.KEY_CHANNEL_COUNT)
            fmt.setInteger(MediaFormat.KEY_PCM_ENCODING, AudioFormat.ENCODING_PCM_16BIT)
            codec = MediaCodec.createDecoderByType(mime)
            codec.configure(fmt, null, null, 0)
            codec.start()

            val out = RandomAccessFile(outWav, "rw")
            out.setLength(0)
            out.write(ByteArray(44))                       // header written at the end
            var bytes = 0L
            var pcmFloat = false
            val info = MediaCodec.BufferInfo()
            var inDone = false
            var outDone = false
            var lastProgress = System.currentTimeMillis()
            val started = lastProgress
            while (!outDone) {
                val now = System.currentTimeMillis()
                // never hang: give up if nothing comes out for 20 s, or the whole song takes over 3 min
                if (now - lastProgress > 20_000 || now - started > 180_000) {
                    Log.w(TAG, "decode stalled, giving up: $inPath"); out.close(); return false
                }
                if (!inDone) {
                    val ib = codec.dequeueInputBuffer(TIMEOUT)
                    if (ib >= 0) {
                        val buf = codec.getInputBuffer(ib)!!
                        val n = ex.readSampleData(buf, 0)
                        if (n < 0) {
                            codec.queueInputBuffer(ib, 0, 0, 0, MediaCodec.BUFFER_FLAG_END_OF_STREAM)
                            inDone = true
                        } else {
                            codec.queueInputBuffer(ib, 0, n, ex.sampleTime, 0)
                            ex.advance()
                        }
                    }
                }
                val ob = codec.dequeueOutputBuffer(info, TIMEOUT)
                when {
                    ob == MediaCodec.INFO_OUTPUT_FORMAT_CHANGED -> {
                        val of = codec.outputFormat
                        rate = of.getInteger(MediaFormat.KEY_SAMPLE_RATE)
                        ch = of.getInteger(MediaFormat.KEY_CHANNEL_COUNT)
                        pcmFloat = of.containsKey(MediaFormat.KEY_PCM_ENCODING) &&
                            of.getInteger(MediaFormat.KEY_PCM_ENCODING) == AudioFormat.ENCODING_PCM_FLOAT
                    }
                    ob >= 0 -> {
                        val buf = codec.getOutputBuffer(ob)!!
                        if (info.size > 0) {
                            buf.position(info.offset); buf.limit(info.offset + info.size)
                            val chunk = if (pcmFloat) floatTo16(buf) else ByteArray(info.size).also { buf.get(it) }
                            out.write(chunk)
                            bytes += chunk.size
                            lastProgress = System.currentTimeMillis()
                        }
                        codec.releaseOutputBuffer(ob, false)
                        if (info.flags and MediaCodec.BUFFER_FLAG_END_OF_STREAM != 0) outDone = true
                    }
                }
            }
            out.seek(0)
            out.write(wavHeader(bytes, rate, ch, 16))
            out.close()
            return bytes > 0
        } catch (e: Exception) {
            Log.e(TAG, "decode failed: $inPath", e)
            return false
        } finally {
            try { codec?.stop(); codec?.release() } catch (_: Exception) {}
            ex.release()
        }
    }

    @JvmStatic
    fun encodeAac(wavPath: String, outPath: String, bitrate: Int): Boolean {
        var codec: MediaCodec? = null
        var muxer: MediaMuxer? = null
        try {
            val f = RandomAccessFile(wavPath, "r")
            val (rate, ch, dataOff, dataLen) = readWavHeader(f)
            val fmt = MediaFormat.createAudioFormat(MediaFormat.MIMETYPE_AUDIO_AAC, rate, ch).apply {
                setInteger(MediaFormat.KEY_AAC_PROFILE, MediaCodecInfo.CodecProfileLevel.AACObjectLC)
                setInteger(MediaFormat.KEY_BIT_RATE, bitrate)
                setInteger(MediaFormat.KEY_MAX_INPUT_SIZE, 16384)
            }
            codec = MediaCodec.createEncoderByType(MediaFormat.MIMETYPE_AUDIO_AAC)
            codec.configure(fmt, null, null, MediaCodec.CONFIGURE_FLAG_ENCODE)
            codec.start()
            File(outPath).delete()
            muxer = MediaMuxer(outPath, MediaMuxer.OutputFormat.MUXER_OUTPUT_MPEG_4)
            var trackIdx = -1
            var muxing = false
            val info = MediaCodec.BufferInfo()
            f.seek(dataOff)
            var readTotal = 0L
            val frameBytes = 2 * ch
            var inDone = false
            var outDone = false
            val tmp = ByteArray(8192)
            while (!outDone) {
                if (!inDone) {
                    val ib = codec.dequeueInputBuffer(TIMEOUT)
                    if (ib >= 0) {
                        val buf = codec.getInputBuffer(ib)!!
                        buf.clear()
                        val want = minOf(buf.capacity(), tmp.size, (dataLen - readTotal).toInt())
                        val n = if (want > 0) f.read(tmp, 0, want - want % frameBytes) else -1
                        val pts = readTotal / frameBytes * 1_000_000L / rate
                        if (n <= 0) {
                            codec.queueInputBuffer(ib, 0, 0, pts, MediaCodec.BUFFER_FLAG_END_OF_STREAM)
                            inDone = true
                        } else {
                            buf.put(tmp, 0, n)
                            codec.queueInputBuffer(ib, 0, n, pts, 0)
                            readTotal += n
                        }
                    }
                }
                val ob = codec.dequeueOutputBuffer(info, TIMEOUT)
                when {
                    ob == MediaCodec.INFO_OUTPUT_FORMAT_CHANGED -> {
                        trackIdx = muxer.addTrack(codec.outputFormat)
                        muxer.start(); muxing = true
                    }
                    ob >= 0 -> {
                        val buf = codec.getOutputBuffer(ob)!!
                        if (info.flags and MediaCodec.BUFFER_FLAG_CODEC_CONFIG != 0) info.size = 0
                        if (info.size > 0 && muxing) {
                            buf.position(info.offset); buf.limit(info.offset + info.size)
                            muxer.writeSampleData(trackIdx, buf, info)
                        }
                        codec.releaseOutputBuffer(ob, false)
                        if (info.flags and MediaCodec.BUFFER_FLAG_END_OF_STREAM != 0) outDone = true
                    }
                }
            }
            f.close()
            return true
        } catch (e: Exception) {
            Log.e(TAG, "encode failed", e)
            return false
        } finally {
            try { codec?.stop(); codec?.release() } catch (_: Exception) {}
            try { muxer?.stop(); muxer?.release() } catch (_: Exception) {}
        }
    }

    private fun floatTo16(buf: ByteBuffer): ByteArray {
        val fb = buf.order(ByteOrder.nativeOrder()).asFloatBuffer()
        val out = ByteBuffer.allocate(fb.remaining() * 2).order(ByteOrder.LITTLE_ENDIAN)
        while (fb.hasRemaining()) {
            val v = (fb.get().coerceIn(-1f, 1f) * 32767f).toInt()
            out.putShort(v.toShort())
        }
        return out.array()
    }

    private fun wavHeader(dataLen: Long, rate: Int, ch: Int, bits: Int): ByteArray {
        val b = ByteBuffer.allocate(44).order(ByteOrder.LITTLE_ENDIAN)
        b.put("RIFF".toByteArray()); b.putInt((36 + dataLen).toInt()); b.put("WAVE".toByteArray())
        b.put("fmt ".toByteArray()); b.putInt(16); b.putShort(1); b.putShort(ch.toShort())
        b.putInt(rate); b.putInt(rate * ch * bits / 8); b.putShort((ch * bits / 8).toShort()); b.putShort(bits.toShort())
        b.put("data".toByteArray()); b.putInt(dataLen.toInt())
        return b.array()
    }

    private data class WavInfo(val rate: Int, val ch: Int, val dataOff: Long, val dataLen: Long)

    private fun readWavHeader(f: RandomAccessFile): WavInfo {
        val h = ByteArray(12); f.readFully(h)
        var rate = 44100; var ch = 2
        while (true) {
            val c = ByteArray(8); f.readFully(c)
            val bb = ByteBuffer.wrap(c).order(ByteOrder.LITTLE_ENDIAN)
            val id = String(c, 0, 4); bb.position(4); val size = bb.int.toLong() and 0xffffffffL
            if (id == "fmt ") {
                val d = ByteArray(size.toInt()); f.readFully(d)
                val db = ByteBuffer.wrap(d).order(ByteOrder.LITTLE_ENDIAN)
                db.short; ch = db.short.toInt(); rate = db.int
            } else if (id == "data") {
                return WavInfo(rate, ch, f.filePointer, size)
            } else {
                f.seek(f.filePointer + size + (size and 1))
            }
        }
    }
}
