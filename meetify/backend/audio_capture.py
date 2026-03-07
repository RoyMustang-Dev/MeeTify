import sounddevice as sd
import numpy as np
import queue
import threading
import sys
import wave

class AudioCapture:
    def __init__(self, sample_rate=16000, channels=1, chunk_size=1024):
        self.sample_rate = sample_rate
        self.channels = channels
        self.chunk_size = chunk_size
        self.q = queue.Queue()
        self.recording = False
        self.stream = None
        self.thread = None

    def _audio_callback(self, indata, frames, time, status):
        """This is called (from a separate thread) for each audio block."""
        if status:
            print(f"Audio status: {status}", file=sys.stderr)
        self.q.put(indata.copy())

    def start_recording(self):
        """Starts the audio recording."""
        self.recording = True
        self.stream = sd.InputStream(
            samplerate=self.sample_rate,
            channels=self.channels,
            dtype='float32',
            callback=self._audio_callback
        )
        self.stream.start()
        print("Recording started. Make sure your microphone/system audio is routed appropriately.")

    def stop_recording(self):
        """Stops the audio recording."""
        self.recording = False
        if self.stream:
            self.stream.stop()
            self.stream.close()
        print("Recording stopped.")

    def get_audio_chunks(self):
        """Yields audio chunks from the queue as long as recording is active."""
        while self.recording or not self.q.empty():
            try:
                # Block for a short time to avoid busy looping
                chunk = self.q.get(timeout=0.1)
                yield chunk
            except queue.Empty:
                continue

    @staticmethod
    def list_devices():
        print(sd.query_devices())

if __name__ == "__main__":
    # Test script for AudioCapture
    try:
        print("Listing available audio devices:")
        AudioCapture.list_devices()
        
        print("\nStarting test recording for 5 seconds...")
        audio_cap = AudioCapture()
        audio_cap.start_recording()
        
        import time
        
        frames = []
        start_time = time.time()
        for chunk in audio_cap.get_audio_chunks():
            frames.append(chunk)
            if time.time() - start_time > 5:
                break
                
        audio_cap.stop_recording()
        print("Test recording complete. Length:", len(frames), "chunks.")
        
    except Exception as e:
        print(f"Error during audio test: {e}")
