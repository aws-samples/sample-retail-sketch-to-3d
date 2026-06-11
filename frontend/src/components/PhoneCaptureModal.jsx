import { useState, useEffect, useRef } from 'react';
import { createPortal } from 'react-dom';
import { QRCodeSVG } from 'qrcode.react';
import { X, Smartphone, Loader2, CheckCircle } from 'lucide-react';
import { fetchAuthSession } from 'aws-amplify/auth';
import { motion, AnimatePresence } from 'framer-motion';
import { getFileUrl } from '../services/storage';

const CAPTURE_API_URL = (import.meta.env.VITE_CAPTURE_API_URL || '').replace(/\/+$/, '');
const APP_URL = window.location.origin;

export default function PhoneCaptureModal({ onCapture, onClose }) {
  const [phase, setPhase] = useState('creating');
  const [qrUrl, setQrUrl] = useState(null);
  const [error, setError] = useState(null);
  const pollingRef = useRef(null);

  useEffect(() => {
    createSession();
    return () => {
      if (pollingRef.current) {
        clearInterval(pollingRef.current);
      }
    };
  }, []);

  async function createSession() {
    try {
      setPhase('creating');
      setError(null);

      const session = await fetchAuthSession();
      const identityId = session.identityId;
      const token = session.tokens?.idToken?.toString();

      const res = await fetch(`${CAPTURE_API_URL}/session`, {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          'Authorization': token,
        },
        body: JSON.stringify({ identityId }),
      });

      if (!res.ok) throw new Error('Failed to create capture session');

      const data = await res.json();
      const captureUrl = `${APP_URL}/capture/${data.token}`;
      setQrUrl(captureUrl);
      setPhase('waiting');

      pollingRef.current = setInterval(async () => {
        try {
          const statusRes = await fetch(`${CAPTURE_API_URL}/session-status?sessionId=${data.sessionId}`);
          if (!statusRes.ok) return;
          const statusData = await statusRes.json();
          if (statusData.status === 'COMPLETED' && statusData.s3Key) {
            clearInterval(pollingRef.current);
            pollingRef.current = null;
            setPhase('received');
            const url = await getFileUrl(statusData.s3Key);
            const response = await fetch(url);
            const blob = await response.blob();
            const file = new File([blob], 'phone-sketch.png', { type: 'image/png' });
            setTimeout(() => onCapture(file), 1000);
          }
        } catch {
          // Ignore transient polling errors
        }
      }, 2000);
    } catch (err) {
      setError(err.message);
      setPhase('error');
    }
  }

  return createPortal(
    <motion.div
      initial={{ opacity: 0 }}
      animate={{ opacity: 1 }}
      exit={{ opacity: 0 }}
      className="fixed inset-0 z-50 flex items-center justify-center bg-luxury-ink/90 backdrop-blur-md p-6"
      onClick={onClose}
    >
      <motion.div
        initial={{ scale: 0.95, opacity: 0 }}
        animate={{ scale: 1, opacity: 1 }}
        exit={{ scale: 0.95, opacity: 0 }}
        transition={{ ease: [0.16, 1, 0.3, 1] }}
        onClick={e => e.stopPropagation()}
        className="bg-luxury-cream border border-luxury-sand/20 p-10 max-w-sm w-full relative"
      >
        <button
          onClick={onClose}
          className="absolute top-4 right-4 text-luxury-sand/60 hover:text-luxury-ink transition-colors"
        >
          <X className="w-4 h-4" />
        </button>

        {phase === 'creating' && (
          <div className="flex flex-col items-center py-8">
            <div className="flex items-center gap-2 mb-4">
              {[0, 1, 2].map((i) => (
                <motion.div
                  key={i}
                  animate={{ opacity: [0.2, 0.8, 0.2] }}
                  transition={{ duration: 1.8, repeat: Infinity, delay: i * 0.3 }}
                  className="w-1 h-1 bg-luxury-bronze rounded-full"
                />
              ))}
            </div>
            <p className="text-[10px] text-luxury-bronze tracking-[0.15em] uppercase font-sans">Creating session</p>
          </div>
        )}

        {phase === 'waiting' && qrUrl && (
          <div className="flex flex-col items-center">
            <Smartphone className="w-6 h-6 text-luxury-bronze/60 mb-3" />
            <p className="font-serif text-xl text-luxury-ink mb-8">Scan with your phone</p>
            <div className="p-5 bg-white border border-luxury-sand/20">
              <QRCodeSVG value={qrUrl} size={180} level="M" />
            </div>
            <p className="mt-8 text-[10px] text-luxury-sand text-center tracking-wide leading-relaxed font-sans">
              Open your camera app and scan the QR code.
              <br />
              No login required on your phone.
            </p>
            <div className="mt-6 flex items-center gap-2 text-luxury-bronze/60">
              <div className="flex items-center gap-1.5">
                {[0, 1, 2].map((i) => (
                  <motion.div
                    key={i}
                    animate={{ opacity: [0.2, 0.8, 0.2] }}
                    transition={{ duration: 1.8, repeat: Infinity, delay: i * 0.3 }}
                    className="w-1 h-1 bg-luxury-bronze/50 rounded-full"
                  />
                ))}
              </div>
              <p className="text-[10px] tracking-[0.15em] uppercase font-sans">Waiting for photo</p>
            </div>
          </div>
        )}

        {phase === 'received' && (
          <div className="flex flex-col items-center py-8">
            <CheckCircle className="w-10 h-10 text-luxury-gold mb-4" />
            <p className="font-serif text-xl text-luxury-ink">Sketch received</p>
          </div>
        )}

        {phase === 'error' && (
          <div className="flex flex-col items-center py-8">
            <p className="text-red-500/80 text-xs mb-4 tracking-wide">{error}</p>
            <button onClick={createSession} className="btn-secondary text-[10px] py-2.5 px-8">
              Try Again
            </button>
          </div>
        )}
      </motion.div>
    </motion.div>,
    document.body
  );
}
