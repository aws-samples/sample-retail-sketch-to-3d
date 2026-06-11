import { useState, useRef, useCallback, useEffect } from 'react';
import { useParams } from 'react-router-dom';
import { Camera, RotateCcw, Send, CheckCircle, AlertCircle, Loader2 } from 'lucide-react';

const CAPTURE_API_URL = (import.meta.env.VITE_CAPTURE_API_URL || '').replace(/\/+$/, '');

export default function PhoneCapture() {
  const { token } = useParams();
  const videoRef = useRef(null);
  const canvasRef = useRef(null);
  const streamRef = useRef(null);

  const [phase, setPhase] = useState('validating');
  const [uploadUrl, setUploadUrl] = useState(null);
  const [capturedImage, setCapturedImage] = useState(null);
  const [previewUrl, setPreviewUrl] = useState(null);
  const [errorMessage, setErrorMessage] = useState('');

  useEffect(() => {
    if (!capturedImage) {
      setPreviewUrl(null);
      return;
    }
    const url = URL.createObjectURL(capturedImage);
    setPreviewUrl(url);
    return () => URL.revokeObjectURL(url);
  }, [capturedImage]);

  useEffect(() => {
    validateToken();
    return () => {
      if (streamRef.current) {
        streamRef.current.getTracks().forEach(t => t.stop());
      }
    };
  }, [token]);

  async function validateToken() {
    try {
      const res = await fetch(`${CAPTURE_API_URL}/upload-url?token=${token}`);
      const data = await res.json();
      if (!res.ok) {
        setErrorMessage(data.error || 'Invalid or expired session');
        setPhase('error');
        return;
      }
      setUploadUrl(data.uploadUrl);
      await startCamera();
    } catch (err) {
      setErrorMessage('Failed to connect. Check your internet connection.');
      setPhase('error');
    }
  }

  async function startCamera() {
    try {
      const stream = await navigator.mediaDevices.getUserMedia({
        video: { facingMode: 'environment', width: { ideal: 1920 }, height: { ideal: 1080 } },
        audio: false,
      });
      streamRef.current = stream;
      setPhase('camera');
    } catch (err) {
      setErrorMessage('Camera access denied. Please allow camera permissions.');
      setPhase('error');
    }
  }

  const capture = useCallback(() => {
    const video = videoRef.current;
    const canvas = canvasRef.current;
    if (!video || !canvas) return;

    canvas.width = video.videoWidth;
    canvas.height = video.videoHeight;
    const ctx = canvas.getContext('2d');
    ctx.drawImage(video, 0, 0);

    canvas.toBlob((blob) => {
      setCapturedImage(blob);
      setPhase('preview');
      if (streamRef.current) {
        streamRef.current.getTracks().forEach(t => t.stop());
      }
    }, 'image/png');
  }, []);

  const retake = useCallback(async () => {
    setCapturedImage(null);
    await startCamera();
  }, []);

  const send = useCallback(async () => {
    if (!capturedImage || !uploadUrl) return;
    setPhase('uploading');
    try {
      const res = await fetch(uploadUrl, {
        method: 'PUT',
        body: capturedImage,
        headers: { 'Content-Type': 'image/png' },
      });
      if (!res.ok) throw new Error(`Upload failed: ${res.status}`);
      setPhase('success');
    } catch (err) {
      setErrorMessage('Upload failed. Please try again.');
      setPhase('error');
    }
  }, [capturedImage, uploadUrl]);

  return (
    <div className="fixed inset-0 bg-luxury-ink flex flex-col">
      <canvas ref={canvasRef} className="hidden" />

      {phase === 'validating' && (
        <div className="flex-1 flex items-center justify-center">
          <Loader2 className="w-8 h-8 animate-spin text-luxury-bronze" />
        </div>
      )}

      {phase === 'camera' && (
        <>
          <video
            ref={(el) => {
              videoRef.current = el;
              if (el && streamRef.current) {
                el.srcObject = streamRef.current;
                el.play().catch(() => {});
              }
            }}
            autoPlay
            playsInline
            muted
            className="flex-1 object-cover w-full"
          />
          <div className="absolute bottom-0 left-0 right-0 pb-12 pt-6 flex justify-center bg-gradient-to-t from-black/60 to-transparent">
            <button
              onClick={capture}
              aria-label="Capture photo"
              className="w-20 h-20 rounded-full bg-white border-4 border-luxury-bronze flex items-center justify-center active:scale-95 transition-transform"
            >
              <Camera className="w-8 h-8 text-luxury-ink" />
            </button>
          </div>
        </>
      )}

      {phase === 'preview' && capturedImage && (
        <>
          <div className="flex-1 flex items-center justify-center p-4">
            <img
              src={previewUrl}
              alt="Captured sketch"
              className="max-w-full max-h-full object-contain"
            />
          </div>
          <div className="absolute bottom-0 left-0 right-0 pb-12 pt-6 flex justify-center gap-6 bg-gradient-to-t from-black/60 to-transparent">
            <button
              onClick={retake}
              className="flex items-center gap-2 px-6 py-3 bg-luxury-charcoal text-luxury-cream rounded-lg"
            >
              <RotateCcw className="w-5 h-5" />
              Retake
            </button>
            <button
              onClick={send}
              className="flex items-center gap-2 px-8 py-3 bg-luxury-bronze text-luxury-cream rounded-lg"
            >
              <Send className="w-5 h-5" />
              Send
            </button>
          </div>
        </>
      )}

      {phase === 'uploading' && (
        <div className="flex-1 flex flex-col items-center justify-center gap-4">
          <Loader2 className="w-10 h-10 animate-spin text-luxury-bronze" />
          <p className="text-luxury-sand text-sm tracking-wider uppercase">Sending sketch...</p>
        </div>
      )}

      {phase === 'success' && (
        <div className="flex-1 flex flex-col items-center justify-center gap-4 px-8 text-center">
          <CheckCircle className="w-16 h-16 text-green-400" />
          <p className="text-luxury-cream text-lg tracking-wide">Sketch sent</p>
          <p className="text-luxury-sand text-sm">You can return to your computer.</p>
        </div>
      )}

      {phase === 'error' && (
        <div className="flex-1 flex flex-col items-center justify-center gap-4 px-8 text-center">
          <AlertCircle className="w-16 h-16 text-red-400" />
          <p className="text-luxury-cream text-lg tracking-wide">Something went wrong</p>
          <p className="text-luxury-sand text-sm">{errorMessage}</p>
        </div>
      )}
    </div>
  );
}
