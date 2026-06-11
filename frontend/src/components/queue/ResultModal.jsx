import { useState, useEffect } from 'react';
import { createPortal } from 'react-dom';
import { motion, AnimatePresence } from 'framer-motion';
import { Download, Box, Film, PenTool, X, Image, Cuboid } from 'lucide-react';
import ModelViewer from '../ModelViewer';
import { getUrl } from 'aws-amplify/storage';

const EASING = [0.16, 1, 0.3, 1];
const toStoragePath = (key) => key && (key.startsWith('public/') ? key : `public/${key}`);

const TABS = [
  { id: 'design', label: 'Design', icon: Image },
  { id: '3d', label: '3D Model', icon: Cuboid },
];

export default function ResultModal({ job, onClose, onOpenEditor }) {
  const [imageUrl, setImageUrl] = useState(null);
  const [videoUrl, setVideoUrl] = useState(null);
  const [modelUrl, setModelUrl] = useState(null);

  const hasImage = !!job?.result?.imageS3Key;
  const hasModel = !!job?.result?.modelS3Key;
  const availableTabs = TABS.filter(t => {
    if (t.id === 'design') return hasImage;
    if (t.id === '3d') return hasModel || !!job?.result?.videoS3Key;
    return true;
  });
  const [activeTab, setActiveTab] = useState('design');

  useEffect(() => {
    if (!job?.result) return;
    job.result.imageS3Key ? getUrl({ path: toStoragePath(job.result.imageS3Key) }).then(r => setImageUrl(r.url.toString())).catch(() => {}) : null;
    job.result.videoS3Key ? getUrl({ path: toStoragePath(job.result.videoS3Key) }).then(r => setVideoUrl(r.url.toString())).catch(() => {}) : null;
    job.result.modelS3Key ? getUrl({ path: toStoragePath(job.result.modelS3Key) }).then(r => setModelUrl(r.url.toString())).catch(() => {}) : null;
  }, [job?.result]);

  useEffect(() => {
    const handleKeyDown = (e) => { if (e.key === 'Escape') onClose(); };
    document.addEventListener('keydown', handleKeyDown);
    return () => document.removeEventListener('keydown', handleKeyDown);
  }, [onClose]);

  const downloadFile = async (s3Key, filename) => {
    const result = await getUrl({ path: toStoragePath(s3Key) }); const url = result.url.toString();
    if (!url) return;
    const link = document.createElement('a');
    link.href = url;
    link.download = filename;
    link.click();
  };

  return createPortal(
    <AnimatePresence>
      <div className="fixed inset-0 z-50 flex items-center justify-center">
        <motion.div initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }}
          transition={{ duration: 0.3, ease: EASING }}
          className="absolute inset-0 bg-luxury-ink/40 backdrop-blur-md" onClick={onClose} />

        <motion.div
          initial={{ opacity: 0, scale: 0.95, filter: 'blur(8px)' }}
          animate={{ opacity: 1, scale: 1, filter: 'blur(0px)' }}
          exit={{ opacity: 0, scale: 0.95, filter: 'blur(8px)' }}
          transition={{ duration: 0.4, ease: EASING }}
          className="relative w-full max-w-3xl max-h-[90vh] flex flex-col mx-4 bg-white/80 backdrop-blur-sm border border-luxury-sand/20"
        >
          <button onClick={onClose} className="absolute top-4 right-4 z-10 w-8 h-8 flex items-center justify-center bg-luxury-sand/10 hover:bg-luxury-sand/20 text-luxury-ink transition-colors" aria-label="Close">
            <X className="w-4 h-4" />
          </button>

          <div className="px-6 md:px-8 pt-6 pb-0 flex-shrink-0">
            <div className="mb-4">
              {job?.garmentType && (
                <p className="text-[10px] uppercase tracking-[0.2em] text-luxury-bronze font-sans font-medium mb-1 capitalize">{job.garmentType}</p>
              )}
              <h2 className="font-serif text-2xl md:text-3xl text-luxury-ink font-light tracking-wide">Your Creation</h2>
            </div>

            {availableTabs.length > 1 && (
              <div className="flex border-b border-luxury-sand/20" role="tablist">
                {availableTabs.map(({ id, label, icon: Icon }) => (
                  <button key={id} role="tab" aria-selected={activeTab === id}
                    onClick={() => setActiveTab(id)}
                    className={`relative flex items-center gap-2 px-5 py-2.5 text-[10px] tracking-[0.12em] uppercase font-sans font-medium transition-colors duration-300 ${activeTab === id ? 'text-luxury-ink' : 'text-luxury-sand hover:text-luxury-bronze'}`}>
                    <Icon className="w-3.5 h-3.5" />
                    {label}
                    {activeTab === id && (
                      <motion.div layoutId="result-tab-underline" className="absolute bottom-[-1px] left-0 right-0 h-[2px] bg-luxury-ink"
                        transition={{ type: 'spring', stiffness: 400, damping: 30 }} />
                    )}
                  </button>
                ))}
              </div>
            )}
          </div>

          <div className="flex-1 overflow-y-auto px-6 md:px-8 py-6">
            <AnimatePresence mode="wait">
              {activeTab === 'design' && (
                <motion.div key="design" initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0, y: -8 }} transition={{ duration: 0.2 }}>
                  {imageUrl && (
                    <div className="mb-6">
                      <div className="relative bg-white border border-luxury-sand/20 overflow-hidden">
                        <div className="aspect-square bg-luxury-parchment/30">
                          <img src={imageUrl} alt="Generated design" className="w-full h-full object-contain" />
                        </div>
                      </div>
                    </div>
                  )}
                  <div className="grid grid-cols-2 gap-3">
                    <button onClick={() => downloadFile(job.result?.imageS3Key, `clothing-design-${Date.now()}.png`)}
                      className="flex items-center justify-center gap-2.5 btn-primary text-[10px]">
                      <Download className="w-3.5 h-3.5" /> Download PNG
                    </button>
                    {job.result?.modelS3Key && (
                      <button onClick={() => downloadFile(job.result.modelS3Key, `clothing-model-${Date.now()}.glb`)}
                        className="flex items-center justify-center gap-2.5 btn-primary text-[10px]">
                        <Box className="w-3.5 h-3.5" /> Download 3D
                      </button>
                    )}
                  </div>
                </motion.div>
              )}

              {activeTab === '3d' && (
                <motion.div key="3d" initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0, y: -8 }} transition={{ duration: 0.2 }}>
                  {modelUrl && (
                    <div className="mb-6">
                      <ModelViewer modelUrl={modelUrl} />
                    </div>
                  )}
                  {videoUrl && (
                    <div className="mb-6">
                      <p className="text-[10px] uppercase tracking-[0.2em] text-luxury-bronze font-sans font-medium mb-3">Turntable Video</p>
                      <div className="relative overflow-hidden bg-white border border-luxury-sand/20">
                        <video src={videoUrl} controls autoPlay loop muted className="w-full" />
                      </div>
                    </div>
                  )}
                  <div className="grid grid-cols-2 gap-3">
                    {job.result?.modelS3Key && (
                      <button onClick={() => downloadFile(job.result.modelS3Key, `clothing-model-${Date.now()}.glb`)}
                        className="flex items-center justify-center gap-2.5 btn-primary text-[10px]">
                        <Box className="w-3.5 h-3.5" /> Download 3D
                      </button>
                    )}
                    {job.result?.videoS3Key && (
                      <button onClick={() => downloadFile(job.result.videoS3Key, `clothing-turntable-${Date.now()}.mp4`)}
                        className="flex items-center justify-center gap-2.5 btn-primary text-[10px]">
                        <Film className="w-3.5 h-3.5" /> Download MP4
                      </button>
                    )}
                    <button onClick={() => modelUrl && onOpenEditor(modelUrl)}
                      className="flex items-center justify-center gap-2.5 btn-secondary text-[10px]">
                      <PenTool className="w-3.5 h-3.5" /> Open in Editor
                    </button>
                  </div>
                </motion.div>
              )}
            </AnimatePresence>
          </div>
        </motion.div>
      </div>
    </AnimatePresence>,
    document.body
  );
}
