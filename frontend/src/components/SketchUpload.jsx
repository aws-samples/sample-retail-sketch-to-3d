import { useCallback, useState, useEffect } from 'react';
import { useDropzone } from 'react-dropzone';
import { Upload, X, Smartphone, Camera } from 'lucide-react';
import { motion, AnimatePresence } from 'framer-motion';
import PhoneCaptureModal from './PhoneCaptureModal';

const isMobile = navigator.maxTouchPoints > 0 && window.matchMedia('(max-width: 768px)').matches;

export default function SketchUpload({ sketch, onSketchChange }) {
  const [previewUrl, setPreviewUrl] = useState(null);
  const [uploadError, setUploadError] = useState(null);
  const [showCaptureModal, setShowCaptureModal] = useState(false);

  useEffect(() => {
    if (sketch) {
      const url = URL.createObjectURL(sketch);
      setPreviewUrl(url);
      return () => URL.revokeObjectURL(url);
    } else {
      setPreviewUrl(null);
    }
  }, [sketch]);

  const onDrop = useCallback((acceptedFiles) => {
    if (acceptedFiles.length > 0) {
      setUploadError(null);
      onSketchChange(acceptedFiles[0]);
    }
  }, [onSketchChange]);

  const onDropRejected = useCallback((fileRejections) => {
    const rejection = fileRejections[0];
    if (rejection) {
      const error = rejection.errors[0];
      if (error?.code === 'file-too-large') {
        setUploadError('File is too large. Maximum size is 10MB.');
      } else if (error?.code === 'file-invalid-type') {
        setUploadError('Invalid file type. Please upload a PNG or JPEG image.');
      } else {
        setUploadError(error?.message || 'File upload rejected.');
      }
    }
  }, []);

  const { getRootProps, getInputProps, isDragActive } = useDropzone({
    onDrop,
    onDropRejected,
    accept: { 'image/png': ['.png'], 'image/jpeg': ['.jpg', '.jpeg'] },
    maxFiles: 1,
    maxSize: 10 * 1024 * 1024,
    multiple: false,
  });

  const removeSketch = () => onSketchChange(null);

  const handlePhoneCapture = (file) => {
    setShowCaptureModal(false);
    onSketchChange(file);
  };

  return (
    <div className="w-full h-full flex flex-col">
      <p className="section-label mb-4 short:mb-2">Your Sketch</p>

      <AnimatePresence mode="wait">
        {!sketch ? (
          <motion.div
            key="upload-options"
            initial={{ opacity: 0, y: 20 }}
            animate={{ opacity: 1, y: 0 }}
            exit={{ opacity: 0, y: -20 }}
            className="flex flex-col flex-1 gap-4"
          >
            <div
              {...getRootProps()}
              className={`
                cursor-pointer transition-all duration-500 relative rounded-[4px]
                flex-1 min-h-[360px] short:min-h-[220px] flex items-center justify-center
                ${isDragActive
                  ? 'bg-luxury-beige/40 outline outline-2 outline-luxury-gold'
                  : 'bg-white hover:bg-luxury-cream/40'
                }
              `}
              style={{
                boxShadow: isDragActive
                  ? 'rgba(184, 152, 111, 0.3) 0px 0px 0px 1px inset'
                  : 'rgba(0, 0, 0, 0.075) 0px 0px 0px 0.5px inset'
              }}
            >
              <input {...getInputProps()} aria-label="Upload sketch image" />
              <div className="flex flex-col items-center justify-center text-center px-8 py-10 short:py-5">
                <motion.div
                  animate={isDragActive ? { scale: 1.1, y: -4 } : { scale: 1, y: 0 }}
                  transition={{ type: 'spring', stiffness: 300, damping: 20 }}
                >
                  <Upload className={`w-10 h-10 short:w-7 short:h-7 mb-5 short:mb-2 transition-colors duration-300 ${isDragActive ? 'text-luxury-gold' : 'text-editorial-slate'}`} />
                </motion.div>
                <p className="font-serif text-2xl short:text-lg text-luxury-ink mb-2 short:mb-1" style={{ fontWeight: 300, letterSpacing: '-0.02em' }}>
                  {isDragActive ? 'Release to upload' : 'Drop your sketch'}
                </p>
                <p className="text-xs text-editorial-gravel tracking-wide mb-6 short:mb-3">
                  PNG or JPEG, up to 10 MB
                </p>
                <span className="btn-secondary pointer-events-none">
                  Browse files
                </span>
              </div>
            </div>

            <div className="flex justify-center">
              {isMobile ? (
                <label className="flex items-center gap-2.5 text-[10px] tracking-[0.15em] uppercase text-editorial-gravel font-sans font-medium cursor-pointer hover:text-luxury-ink transition-colors">
                  <Camera className="w-3.5 h-3.5" />
                  Take Photo
                  <input
                    type="file"
                    accept="image/*"
                    capture="environment"
                    className="hidden"
                    onChange={(e) => {
                      if (e.target.files?.[0]) onSketchChange(e.target.files[0]);
                    }}
                  />
                </label>
              ) : (
                <button
                  type="button"
                  onClick={() => setShowCaptureModal(true)}
                  className="flex items-center gap-2.5 text-[10px] tracking-[0.15em] uppercase text-editorial-gravel font-sans font-medium hover:text-luxury-ink transition-colors"
                >
                  <Smartphone className="w-3.5 h-3.5" />
                  Capture from Phone
                </button>
              )}
            </div>
          </motion.div>
        ) : (
          <motion.div
            key="preview"
            initial={{ opacity: 0, scale: 0.97, filter: 'blur(8px)' }}
            animate={{ opacity: 1, scale: 1, filter: 'blur(0px)' }}
            exit={{ opacity: 0, scale: 0.97 }}
            transition={{ duration: 0.6, ease: [0.16, 1, 0.3, 1] }}
            className="relative product-card flex flex-col flex-1"
          >
            <button
              onClick={removeSketch}
              aria-label="Remove sketch"
              className="absolute top-3 right-3 z-10 bg-luxury-ink/80 text-luxury-cream w-7 h-7 rounded-full flex items-center justify-center hover:bg-luxury-ink transition-colors"
            >
              <X className="w-3.5 h-3.5" />
            </button>
            <div className="relative flex-1 min-h-[360px] short:min-h-[220px] overflow-hidden bg-luxury-parchment/30 rounded-t-[4px]">
              {previewUrl && (
                <img src={previewUrl} alt="Sketch preview" className="w-full h-full object-contain" />
              )}
            </div>
            <div className="px-5 py-4 flex items-center justify-between" style={{ borderTop: '1px solid #E5E2DB' }}>
              <p className="text-[10px] uppercase tracking-[0.15em] text-editorial-gravel font-sans truncate">{sketch.name}</p>
              <p className="mono-meta ml-3 flex-shrink-0">{(sketch.size / 1024).toFixed(1)} KB</p>
            </div>
          </motion.div>
        )}
      </AnimatePresence>

      {uploadError && (
        <p className="text-red-500/80 text-xs mt-3 tracking-wide">{uploadError}</p>
      )}

      <AnimatePresence>
        {showCaptureModal && (
          <PhoneCaptureModal
            onCapture={handlePhoneCapture}
            onClose={() => setShowCaptureModal(false)}
          />
        )}
      </AnimatePresence>
    </div>
  );
}
