import React, { useState, useEffect, useCallback, useRef } from 'react';
import { motion, AnimatePresence } from 'framer-motion';
import { list } from 'aws-amplify/storage';
import { fetchAuthSession } from 'aws-amplify/auth';
import { Download, Box, PenTool, Image, Cuboid } from 'lucide-react';
import ModelViewer from './ModelViewer';
import { getUrl } from 'aws-amplify/storage';

export default function Gallery({ onOpenEditor, onCreateClick }) {
  const [creations, setCreations] = useState([]);
  const [loading, setLoading] = useState(true);
  const [selectedCreation, setSelectedCreation] = useState(null);
  const [loadError, setLoadError] = useState(false);
  const [activeFilter, setActiveFilter] = useState('all');
  const PAGE_SIZE = 12;
  const [visibleCount, setVisibleCount] = useState(PAGE_SIZE);

  useEffect(() => {
    loadCreations();
  }, []);

  const loadCreations = async () => {
    setLoading(true);
    setLoadError(false);
    try {
      const session = await fetchAuthSession();
      const identityId = session.identityId;

      const prefix = `public/users/${identityId}/outputs/`;

      const result = await list({
        path: prefix,
      });

      // Group by base ID across {id}.png/.glb/.mp4 (and {id}_display.png).
      // Variant files {id}_v0..v4.png are intermediate and skipped.
      const grouped = {};
      for (const item of result.items) {
        const itemPath = item.path || item.key;
        const filename = itemPath.split('/').pop();

        if (/_v\d+\.png$/.test(filename)) continue;

        const baseName = filename.replace(/(_display)?\.(png|glb|mp4)$/, '');
        const ext = filename.split('.').pop();

        if (!grouped[baseName]) {
          grouped[baseName] = {
            id: baseName,
            createdAt: item.lastModified,
          };
        }

        if (ext === 'png') {
          if (filename.includes('_display') || !grouped[baseName].imageKey) {
            grouped[baseName].imageKey = itemPath;
          }
        } else if (ext === 'glb') {
          grouped[baseName].modelKey = itemPath;
        } else if (ext === 'mp4') {
          grouped[baseName].videoKey = itemPath;
        }
      }

      const creationsList = Object.values(grouped)
        .filter(c => c.imageKey)
        .sort((a, b) => new Date(b.createdAt) - new Date(a.createdAt));

      // Thumbnails are resolved lazily by GalleryCard.
      setCreations(creationsList);
    } catch (error) {
      console.error('Error loading creations:', error);
      setLoadError(true);
    } finally {
      setLoading(false);
    }
  };

  const openCreation = useCallback(async (creation) => {
    try {
      const imageUrl = await getUrl({ path: creation.imageKey }).then(r => r.url.toString()).catch(() => null);
      const modelUrl = creation.modelKey ? await getUrl({ path: creation.modelKey }).then(r => r.url.toString()).catch(() => null) : null;
      setSelectedCreation({ ...creation, imageUrl, modelUrl });
    } catch (e) {
      console.error('Error opening creation:', e);
    }
  }, []);

  const downloadFile = async (path, filename) => {
    try {
      const url = await getUrl({ path }).then(r => r.url.toString()).catch(() => null);
      if (!url) return;
      const link = document.createElement('a');
      link.href = url;
      link.download = filename;
      link.click();
    } catch (e) {
      console.error('Error downloading file:', e);
    }
  };

  if (loading) {
    return (
      <div className="grid grid-cols-2 md:grid-cols-3 lg:grid-cols-4 gap-3">
        {Array.from({ length: 8 }).map((_, i) => (
          <motion.div
            key={i}
            initial={{ opacity: 0 }}
            animate={{ opacity: [0.4, 0.7, 0.4] }}
            transition={{ duration: 1.5, repeat: Infinity, delay: i * 0.08 }}
            className="bg-luxury-sand/10 border border-luxury-sand/15 overflow-hidden"
          >
            <div className="aspect-square bg-luxury-sand/10" />
            <div className="px-3 py-2.5">
              <div className="h-2 bg-luxury-sand/15 w-2/3 rounded-sm" />
            </div>
          </motion.div>
        ))}
      </div>
    );
  }

  if (loadError) {
    return (
      <motion.div initial={{ opacity: 0, y: 16 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: 0.6 }} className="text-center py-24">
        <div className="accent-line max-w-xs mx-auto mb-10" />
        <p className="font-serif text-3xl text-luxury-sand/50 font-light mb-3">Unable to load gallery</p>
        <p className="text-xs text-luxury-sand/40 tracking-[0.15em] uppercase font-sans mb-10">
          Check your connection and try again
        </p>
        <motion.button whileHover={{ scale: 1.02 }} whileTap={{ scale: 0.98 }} onClick={loadCreations} className="btn-primary text-[10px]">
          Retry
        </motion.button>
        <div className="accent-line max-w-xs mx-auto mt-10" />
      </motion.div>
    );
  }

  if (selectedCreation) {
    return (
      <GalleryDetailView
        creation={selectedCreation}
        onBack={() => setSelectedCreation(null)}
        onOpenEditor={onOpenEditor}
        downloadFile={downloadFile}
      />
    );
  }

  if (creations.length === 0) {
    return (
      <motion.div
        initial={{ opacity: 0, y: 16 }}
        animate={{ opacity: 1, y: 0 }}
        transition={{ duration: 0.6 }}
        className="text-center py-24"
      >
        <div className="accent-line max-w-xs mx-auto mb-10" />
        <p className="font-serif text-3xl text-luxury-sand/50 font-light mb-3">No creations yet</p>
        <p className="text-xs text-luxury-sand/40 tracking-[0.15em] uppercase font-sans mb-10">
          Your designs will appear here
        </p>
        {onCreateClick && (
          <motion.button
            whileHover={{ scale: 1.02 }}
            whileTap={{ scale: 0.98 }}
            onClick={onCreateClick}
            className="btn-primary text-[10px]"
          >
            Create your first design
          </motion.button>
        )}
        <div className="accent-line max-w-xs mx-auto mt-10" />
      </motion.div>
    );
  }

  return (
    <div>
      <GalleryFilterBar
        creations={creations}
        activeFilter={activeFilter}
        onFilterChange={(f) => { setActiveFilter(f); setVisibleCount(PAGE_SIZE); }}
      />

      <div className="grid grid-cols-2 md:grid-cols-3 lg:grid-cols-4 gap-3">
        {creations
          .filter(c => {
            if (activeFilter === 'all') return true;
            if (activeFilter === 'designs') return !!c.imageKey;
            if (activeFilter === '3d') return !!c.modelKey;
            return true;
          })
          .slice(0, visibleCount)
          .map((creation, index) => (
          <GalleryCard
            key={creation.id}
            creation={creation}
            index={index}
            onOpen={openCreation}
          />
        ))}
      </div>
      {(() => {
        const filteredCount = creations.filter(c => {
          if (activeFilter === 'all') return true;
          if (activeFilter === 'designs') return !!c.imageKey;
          if (activeFilter === '3d') return !!c.modelKey;
          return true;
        }).length;
        return visibleCount < filteredCount ? (
          <div className="mt-6 text-center">
            <motion.button
              whileHover={{ scale: 1.02 }}
              whileTap={{ scale: 0.98 }}
              onClick={() => setVisibleCount(prev => prev + PAGE_SIZE)}
              className="btn-secondary text-[10px] px-8"
            >
              Load More ({filteredCount - visibleCount} remaining)
            </motion.button>
          </div>
        ) : null;
      })()}
    </div>
  );
}

const GALLERY_FILTERS = [
  { id: 'all', label: 'All' },
  { id: 'designs', label: 'Designs' },
  { id: '3d', label: '3D Models' },
];

function GalleryFilterBar({ creations, activeFilter, onFilterChange }) {
  const counts = {
    all: creations.length,
    designs: creations.filter(c => !!c.imageKey).length,
    '3d': creations.filter(c => !!c.modelKey).length,
  };

  return (
    <div className="flex items-center gap-2 mb-4 overflow-x-auto pb-1">
      {GALLERY_FILTERS.map(({ id, label }) => {
        const count = counts[id];
        if (id !== 'all' && count === 0) return null;
        const isActive = activeFilter === id;
        return (
          <button
            key={id}
            onClick={() => onFilterChange(id)}
            className={`flex items-center gap-1.5 px-3.5 py-1.5 text-[10px] uppercase tracking-[0.1em] font-sans font-medium border transition-all duration-200 whitespace-nowrap ${
              isActive
                ? 'bg-luxury-ink text-white border-luxury-ink'
                : 'bg-transparent text-luxury-sand border-luxury-sand/30 hover:border-luxury-bronze hover:text-luxury-bronze'
            }`}
          >
            {label}
            <span className={`text-[9px] ${isActive ? 'text-white/60' : 'text-luxury-sand/50'}`}>
              {count}
            </span>
          </button>
        );
      })}
    </div>
  );
}

const GALLERY_TABS = [
  { id: 'design', label: 'Design', icon: Image },
  { id: '3d', label: '3D Model', icon: Cuboid },
];

function GalleryDetailView({ creation, onBack, onOpenEditor, downloadFile }) {
  const hasImage = !!creation.imageUrl;
  const hasModel = !!creation.modelUrl;

  const availableTabs = GALLERY_TABS.filter(t => {
    if (t.id === 'design') return hasImage;
    if (t.id === '3d') return hasModel;
    return true;
  });

  const [activeTab, setActiveTab] = useState('design');

  return (
    <motion.div initial={{ opacity: 0 }} animate={{ opacity: 1 }}>
      <button
        onClick={onBack}
        className="text-[10px] tracking-[0.15em] uppercase text-luxury-bronze font-sans font-medium hover:text-luxury-ink transition-colors mb-3 short:mb-2 md:mb-4"
      >
        &larr; Back to Gallery
      </button>

      {availableTabs.length > 1 && (
        <div className="flex border-b border-luxury-sand/20 mb-4 short:mb-2 md:mb-6" role="tablist">
          {availableTabs.map(({ id, label, icon: Icon }) => (
            <button
              key={id}
              role="tab"
              aria-selected={activeTab === id}
              onClick={() => setActiveTab(id)}
              className={`relative flex items-center gap-2 px-5 py-2 short:py-1.5 md:py-2.5 text-[10px] tracking-[0.12em] uppercase font-sans font-medium transition-colors duration-300 ${
                activeTab === id ? 'text-luxury-ink' : 'text-luxury-sand hover:text-luxury-bronze'
              }`}
            >
              <Icon className="w-3.5 h-3.5" />
              {label}
              {activeTab === id && (
                <motion.div
                  layoutId="gallery-tab-underline"
                  className="absolute bottom-[-1px] left-0 right-0 h-[2px] bg-luxury-ink"
                  transition={{ type: 'spring', stiffness: 400, damping: 30 }}
                />
              )}
            </button>
          ))}
        </div>
      )}

      <AnimatePresence mode="wait">
        {activeTab === 'design' && (
          <motion.div key="design" initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0, y: -8 }} transition={{ duration: 0.2 }}>
            <motion.div
              initial={{ opacity: 0, scale: 0.97, filter: 'blur(8px)' }}
              animate={{ opacity: 1, scale: 1, filter: 'blur(0px)' }}
              transition={{ duration: 0.6, ease: [0.16, 1, 0.3, 1] }}
            >
              <div className="bg-white/80 border border-luxury-sand/20 overflow-hidden">
                <img
                  src={creation.imageUrl}
                  alt="Creation"
                  className="w-full aspect-square short:aspect-auto short:h-[55vh] short:max-h-[500px] object-contain bg-luxury-parchment/30"
                />
              </div>
              <div className="grid grid-cols-2 gap-3 mt-4">
                <button
                  onClick={() => downloadFile(creation.imageKey, `design-${creation.id}.png`)}
                  className="flex items-center justify-center gap-2.5 btn-primary text-[10px]"
                >
                  <Download className="w-3.5 h-3.5" />
                  Download PNG
                </button>
                {creation.modelKey && (
                  <button
                    onClick={() => downloadFile(creation.modelKey, `model-${creation.id}.glb`)}
                    className="flex items-center justify-center gap-2.5 btn-primary text-[10px]"
                  >
                    <Box className="w-3.5 h-3.5" />
                    Download 3D
                  </button>
                )}
              </div>
            </motion.div>
          </motion.div>
        )}

        {activeTab === '3d' && hasModel && (
          <motion.div key="3d" initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0, y: -8 }} transition={{ duration: 0.2 }}>
            <div className="relative" style={{ touchAction: 'none' }}>
              <ModelViewer modelUrl={creation.modelUrl} />
            </div>
            <div className="grid grid-cols-2 gap-3 mt-5">
              <button
                onClick={() => downloadFile(creation.modelKey, `model-${creation.id}.glb`)}
                className="flex items-center justify-center gap-2.5 btn-primary text-[10px]"
              >
                <Box className="w-3.5 h-3.5" />
                Download 3D
              </button>
              {onOpenEditor && (
                <button
                  onClick={() => onOpenEditor(creation.modelUrl)}
                  className="flex items-center justify-center gap-2.5 btn-secondary text-[10px]"
                >
                  <PenTool className="w-3.5 h-3.5" />
                  Open in Editor
                </button>
              )}
            </div>
          </motion.div>
        )}
      </AnimatePresence>
    </motion.div>
  );
}

const GalleryCard = React.memo(function GalleryCard({ creation, index, onOpen }) {
  const [thumbUrl, setThumbUrl] = useState(null);
  const cardRef = useRef(null);

  // Lazy load thumbnail when card enters viewport
  useEffect(() => {
    if (!creation.imageKey) return;
    const observer = new IntersectionObserver(
      ([entry]) => {
        if (entry.isIntersecting) {
          const path = creation.imageKey.startsWith('public/') ? creation.imageKey : `public/${creation.imageKey}`;
          getUrl({ path }).then(r => setThumbUrl(r.url.toString())).catch(() => {});
          observer.disconnect();
        }
      },
      { rootMargin: '200px' }
    );
    if (cardRef.current) observer.observe(cardRef.current);
    return () => observer.disconnect();
  }, [creation.imageKey]);

  return (
    <motion.button
      ref={cardRef}
      initial={{ opacity: 0, y: 16 }}
      animate={{ opacity: 1, y: 0 }}
      transition={{ delay: Math.min(index * 0.04, 0.4), duration: 0.4 }}
      whileHover={{ y: -4, transition: { duration: 0.2 } }}
      whileTap={{ scale: 0.98 }}
      onClick={() => onOpen(creation)}
      className="bg-white/60 border border-luxury-sand/20 hover:border-luxury-bronze/40 hover:shadow-md transition-all duration-300 group overflow-hidden"
    >
      <div className="aspect-square bg-luxury-parchment/20 overflow-hidden">
        {thumbUrl ? (
          <img src={thumbUrl} alt="Creation" className="w-full h-full object-contain group-hover:scale-[1.03] transition-transform duration-500" loading="lazy" />
        ) : (
          <div className="w-full h-full flex items-center justify-center">
            <div className="w-6 h-6 border-2 border-luxury-sand/30 border-t-luxury-bronze rounded-full animate-spin" />
          </div>
        )}
      </div>
      <div className="px-3 py-2.5 flex items-center justify-between">
        <span className="text-[10px] text-luxury-sand tracking-wide font-sans">
          {new Date(creation.createdAt).toLocaleDateString()}
        </span>
        <div className="flex items-center gap-1.5">
          {creation.modelKey && <Box className="w-3 h-3 text-luxury-bronze/40" />}
        </div>
      </div>
    </motion.button>
  );
});
