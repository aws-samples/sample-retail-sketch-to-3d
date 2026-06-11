import { useState, useEffect, lazy, Suspense } from 'react';
import { motion } from 'framer-motion';
import { PlusCircle, FolderOpen, Loader2 } from 'lucide-react';
import SketchUpload from './components/SketchUpload';
import SketchSamples from './components/SketchSamples';
import ProductOptions from './components/ProductOptions';
import AdvancedSettings from './components/AdvancedSettings';
import MoodboardGallery from './components/MoodboardGallery';
import Gallery from './components/Gallery';
import ErrorBoundary from './components/ErrorBoundary';
import SplitLayout from './components/SplitLayout';
import OnboardingHints from './components/OnboardingHints';
import QueuePanel from './components/queue/QueuePanel';
import VariantDrawer from './components/queue/VariantDrawer';
import ResultModal from './components/queue/ResultModal';
import BottomSheet from './components/queue/BottomSheet';
import useJobQueue from './hooks/useJobQueue';

const ThreeEditor = lazy(() => import('./components/editor/ThreeEditor'));

function App({ signOut }) {
  const {
    sketch,
    setSketch,
    productOptions,
    setProductOptions,
    advancedSettings,
    setAdvancedSettings,
    sketchAnalyzing,
    sketchDetected,
    redetectSketch,
    jobs,
    addJob,
    addMoodboardJob,
    selectVariant,
    removeJob,
    activeDrawerJobId,
    openDrawer,
    closeDrawer,
    activeModalJobId,
    openModal,
    closeModal,
  } = useJobQueue();

  const [activeTab, setActiveTab] = useState('create');
  const [editorModelUrl, setEditorModelUrl] = useState(null);
  const [previousTab, setPreviousTab] = useState('create');
  const [isMobile, setIsMobile] = useState(false);
  const [isQueueExpanded, setIsQueueExpanded] = useState(false);
  const [userDidGenerate, setUserDidGenerate] = useState(false);

  // Push history entries when modals/drawers open so the browser back
  // gesture (trackpad swipe-back) closes them instead of leaving the app.
  useEffect(() => {
    const handlePopState = () => {
      if (activeModalJobId) {
        closeModalWithHistory();
      } else if (activeDrawerJobId) {
        closeDrawerWithHistory();
      } else if (activeTab === 'editor') {
        closeEditorWithHistory();
      }
    };
    window.addEventListener('popstate', handlePopState);
    return () => window.removeEventListener('popstate', handlePopState);
  }, [activeModalJobId, activeDrawerJobId, activeTab]);

  const openModalWithHistory = (jobId) => {
    window.history.pushState({ overlay: 'modal' }, '');
    openModal(jobId);
  };
  const closeModalWithHistory = () => {
    closeModal();
  };
  const openDrawerWithHistory = (jobId) => {
    window.history.pushState({ overlay: 'drawer' }, '');
    openDrawer(jobId);
  };
  const closeDrawerWithHistory = () => {
    closeDrawer();
  };
  const openEditorWithHistory = (modelUrl) => {
    window.history.pushState({ overlay: 'editor' }, '');
    setEditorModelUrl(modelUrl);
    setPreviousTab(activeTab);
    setActiveTab('editor');
  };
  const closeEditorWithHistory = () => {
    setEditorModelUrl(null);
    setActiveTab(previousTab);
  };

  useEffect(() => {
    const mql = window.matchMedia('(max-width: 767px)');
    const handler = (e) => setIsMobile(e.matches);
    setIsMobile(mql.matches);
    mql.addEventListener('change', handler);
    return () => mql.removeEventListener('change', handler);
  }, []);

  const handleAddJob = async () => {
    await addJob();
    setUserDidGenerate(true);
  };

  const handleAddMoodboardJob = async (id) => {
    await addMoodboardJob(id);
    setUserDidGenerate(true);
  };

  const handleJobCardClick = (jobId) => {
    const job = jobs.find(j => j.id === jobId);
    if (!job) return;
    if (job.status === 'action_required') openDrawerWithHistory(jobId);
    else if (job.status === 'ready') openModalWithHistory(jobId);
  };

  if (activeTab === 'editor') {
    return (
      <ErrorBoundary>
        <Suspense
          fallback={
            <div className="fixed inset-0 flex items-center justify-center bg-luxury-cream">
              <Loader2 className="w-8 h-8 animate-spin text-luxury-bronze" />
            </div>
          }
        >
          <ThreeEditor modelUrl={editorModelUrl} onBack={closeEditorWithHistory} />
        </Suspense>
      </ErrorBoundary>
    );
  }

  return (
    <div className="min-h-screen flex flex-col overflow-x-hidden">
      <header className="px-4 sm:px-6 lg:px-8 pt-4 short:pt-3 pb-3 short:pb-2">
        <motion.div
          initial={{ opacity: 0, y: -8 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ duration: 0.6, ease: [0.16, 1, 0.3, 1] }}
          className="max-w-[1480px] mx-auto flex items-baseline justify-between gap-4"
        >
          <div className="flex items-baseline gap-4 min-w-0">
            <h1 className="masthead text-luxury-ink text-lg short:text-base md:text-xl whitespace-nowrap">
              Sketch-to-3D
            </h1>
            <span className="hidden md:inline text-[10px] tracking-[0.25em] uppercase font-sans text-editorial-gravel whitespace-nowrap">
              AI Design Studio
            </span>
          </div>
          {signOut && (
            <button
              onClick={signOut}
              className="text-[10px] tracking-[0.15em] uppercase text-editorial-gravel font-sans font-medium hover:text-luxury-ink transition-colors duration-300 whitespace-nowrap"
            >
              Sign Out
            </button>
          )}
        </motion.div>
      </header>

      <main className="flex-1 px-4 sm:px-6 lg:px-8 pb-12 short:pb-4" role="tabpanel" aria-labelledby={`tab-${activeTab}`} tabIndex={0}>
        <SplitLayout
          hasJobs={jobs.length > 0}
          hasActiveJobs={jobs.length > 0}
          isQueueExpanded={isQueueExpanded}
          onToggleQueue={setIsQueueExpanded}
          studio={
            <motion.div
              key="main"
              initial={{ opacity: 0 }}
              animate={{ opacity: 1 }}
              transition={{ duration: 0.3 }}
              className="max-w-[1480px] mx-auto space-y-4 short:space-y-2"
            >
              {activeTab === 'create' && (
                <OnboardingHints
                  hasSketch={!!sketch}
                  userDidGenerate={userDidGenerate}
                />
              )}

              <div className="grid grid-cols-1 lg:grid-cols-[260px_minmax(0,1fr)_260px] short:lg:grid-cols-[240px_minmax(0,1fr)_240px] gap-6 lg:gap-8 short:lg:gap-4 items-start short:lg:items-stretch">
                {activeTab === 'create' ? (
                  <motion.aside
                    initial={{ opacity: 0, x: -20 }}
                    animate={{ opacity: 1, x: 0 }}
                    transition={{ duration: 0.6, ease: [0.16, 1, 0.3, 1] }}
                    className="order-2 lg:order-1 lg:sticky lg:top-4"
                  >
                    <SketchSamples
                      onSketchChange={setSketch}
                      disabled={!!sketch}
                      currentSketchName={sketch?.name}
                    />
                  </motion.aside>
                ) : (
                  <div className="hidden lg:block order-2 lg:order-1" aria-hidden="true" />
                )}

                <motion.section
                  initial={{ opacity: 0, y: 24 }}
                  animate={{ opacity: 1, y: 0 }}
                  transition={{ duration: 0.6, ease: [0.16, 1, 0.3, 1] }}
                  className="order-1 lg:order-2 flex flex-col short:lg:h-full min-w-0"
                >
                  <div className="flex items-end pl-3 md:pl-4 -mb-px" role="tablist">
                    {[
                      { id: 'create', icon: PlusCircle, label: 'Create' },
                      { id: 'gallery', icon: FolderOpen, label: 'My Creations' },
                    ].map(({ id, icon: Icon, label }) => {
                      const selected = activeTab === id;
                      return (
                        <button
                          key={id}
                          id={`tab-${id}`}
                          role="tab"
                          aria-selected={selected}
                          onClick={() => setActiveTab(id)}
                          className={`relative flex items-center gap-2 px-5 short:px-4 py-2.5 short:py-2 text-[11px] tracking-[0.15em] uppercase font-sans font-medium transition-colors duration-300 rounded-t-[6px] border border-b-0 ${
                            selected
                              ? 'text-luxury-ink bg-white border-transparent z-10'
                              : 'text-editorial-gravel hover:text-luxury-bronze border-transparent'
                          }`}
                          style={selected ? {
                            boxShadow: 'rgba(0, 0, 0, 0.4) 0px -1px 1.143px 0px, rgba(0, 0, 0, 0.04) 0px -2px 8px 0px',
                          } : undefined}
                        >
                          <Icon className="w-3.5 h-3.5" />
                          {label}
                        </button>
                      );
                    })}
                  </div>
                  <div
                    className="bg-white rounded-[8px] rounded-tl-none overflow-hidden flex-1 flex flex-col"
                    style={{
                      boxShadow:
                        'rgba(0, 0, 0, 0.4) 0px 0px 1.143px 0px, rgba(0, 0, 0, 0.04) 0px 4px 16px 0px'
                    }}
                  >
                    {activeTab === 'gallery' ? (
                      <div className="p-6 md:p-8 short:p-4 md:short:p-5 flex-1">
                        <ErrorBoundary>
                          <Gallery
                            onOpenEditor={openEditorWithHistory}
                            onCreateClick={() => setActiveTab('create')}
                          />
                        </ErrorBoundary>
                      </div>
                    ) : (
                      <>
                    <div className="grid grid-cols-1 md:grid-cols-2 md:items-stretch flex-1">
                      <div
                        className="p-6 md:p-8 short:p-4 md:short:p-5 bg-luxury-cream/40 flex flex-col"
                        style={{ borderRight: '1px solid #E5E2DB' }}
                      >
                        <SketchUpload sketch={sketch} onSketchChange={setSketch} />
                      </div>

                      <div className="p-6 md:p-8 short:p-4 md:short:p-5 space-y-6 short:space-y-3 flex flex-col">
                        <ProductOptions
                          values={productOptions}
                          onChange={setProductOptions}
                          analyzing={sketchAnalyzing}
                          detected={sketchDetected}
                          onRedetect={redetectSketch}
                          hasSketch={!!sketch}
                        />

                        <div style={{ borderTop: '1px solid #E5E2DB' }} className="pt-6 short:pt-3">
                          <AdvancedSettings
                            values={advancedSettings}
                            onChange={setAdvancedSettings}
                          />
                        </div>
                      </div>
                    </div>

                    <div
                      className="px-6 md:px-8 py-6 short:py-3 flex justify-center bg-luxury-cream/30"
                      style={{ borderTop: '1px solid #E5E2DB' }}
                    >
                      <motion.button
                        whileHover={{ scale: !sketch ? 1 : 1.02 }}
                        whileTap={{ scale: !sketch ? 1 : 0.98 }}
                        onClick={handleAddJob}
                        disabled={!sketch}
                        className={`btn-primary disabled:opacity-20 disabled:cursor-not-allowed ${
                          sketch ? 'btn-shimmer' : ''
                        }`}
                      >
                        Generate Design
                      </motion.button>
                    </div>
                      </>
                    )}
                    </div>
                  </motion.section>

                {activeTab === 'create' ? (
                  <motion.aside
                    initial={{ opacity: 0, x: 20 }}
                    animate={{ opacity: 1, x: 0 }}
                    transition={{ duration: 0.6, delay: 0.1, ease: [0.16, 1, 0.3, 1] }}
                    className="order-3 lg:sticky lg:top-4"
                  >
                    <MoodboardGallery
                      hasSketch={!!sketch}
                      onSelect={handleAddMoodboardJob}
                    />
                  </motion.aside>
                ) : (
                  <div className="hidden lg:block order-3" aria-hidden="true" />
                )}
              </div>
            </motion.div>
          }
          queuePanel={
            <QueuePanel
              jobs={jobs}
              onJobClick={handleJobCardClick}
              onRemoveJob={removeJob}
              activeDrawerJobId={activeDrawerJobId}
              isExpanded={isQueueExpanded}
            />
          }
        />
      </main>

      {activeDrawerJobId && (
        <VariantDrawer
          job={jobs.find(j => j.id === activeDrawerJobId)}
          onSelect={(jobId, index) => { selectVariant(jobId, index); closeDrawerWithHistory(); }}
          onClose={closeDrawerWithHistory}
        />
      )}

      {activeModalJobId && (() => {
        const modalJob = jobs.find(j => j.id === activeModalJobId);
        if (!modalJob) return null;

        return (
          <ResultModal
            job={modalJob}
            onClose={closeModalWithHistory}
            onOpenEditor={(modelUrl) => { closeModalWithHistory(); openEditorWithHistory(modelUrl); }}
          />
        );
      })()}

      {isMobile && jobs.length > 0 && (
        <BottomSheet
          jobs={jobs}
          onJobClick={handleJobCardClick}
          activeJobCount={jobs.filter(j => j.status !== 'ready' && j.status !== 'error').length}
        />
      )}

      <footer className={`py-8 short:py-3 text-center transition-all duration-500 ${jobs.length > 0 ? 'py-3 short:py-2 opacity-50' : ''}`}>
        <div className={`accent-line max-w-xs mx-auto ${jobs.length > 0 ? 'mb-2' : 'mb-6 short:mb-2'}`} />
        <p className="mono-meta text-editorial-slate" style={{ fontSize: '10px', letterSpacing: '0.15em', textTransform: 'uppercase' }}>
          Sketch · Garment · 3D
        </p>
        {jobs.length === 0 && (
          <p className="text-[9px] tracking-[0.25em] uppercase text-editorial-gravel/60 font-sans mt-2">
            Built on AWS · Est. 2026
          </p>
        )}
      </footer>
    </div>
  );
}

export default App;
