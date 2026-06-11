import { useCallback } from 'react';
import { GLTFExporter } from 'three/examples/jsm/exporters/GLTFExporter.js';

export default function useGlbExport(modelRef) {
  const exportGlb = useCallback(() => {
    const model = modelRef?.current;
    if (!model) return;

    const exporter = new GLTFExporter();
    exporter.parse(
      model,
      (result) => {
        const blob = new Blob([result], { type: 'application/octet-stream' });
        const url = URL.createObjectURL(blob);
        const link = document.createElement('a');
        link.href = url;
        link.download = `edited-model-${Date.now()}.glb`;
        link.click();
        URL.revokeObjectURL(url);
      },
      (error) => {
        console.error('GLB export failed:', error);
      },
      { binary: true }
    );
  }, [modelRef]);

  return exportGlb;
}
