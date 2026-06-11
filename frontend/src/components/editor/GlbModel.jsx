import { useRef, useEffect, useMemo } from 'react';
import { useThree } from '@react-three/fiber';
import { useGLTF, TransformControls } from '@react-three/drei';
import * as THREE from 'three';

export default function GlbModel({
  url,
  transformMode,
  onStatsUpdate,
  materialOverrides,
  resetCounter,
  modelRef,
}) {
  const { scene } = useGLTF(url);
  const groupRef = useRef();
  const transformRef = useRef();
  const originalMaterials = useRef(new Map());
  const { camera } = useThree();

  // Clone the scene so we don't mutate the useGLTF cache.
  const clonedScene = useMemo(() => {
    const clone = scene.clone(true);

    clone.traverse((child) => {
      if (child.isMesh && child.material) {
        const mat = child.material.clone();
        originalMaterials.current.set(child.uuid, mat);
      }
    });

    return clone;
  }, [scene]);

  useEffect(() => {
    if (!clonedScene) return;

    const box = new THREE.Box3().setFromObject(clonedScene);
    const center = box.getCenter(new THREE.Vector3());
    const size = box.getSize(new THREE.Vector3());
    const maxDim = Math.max(size.x, size.y, size.z);
    const scale = maxDim > 0 ? 2 / maxDim : 1;

    clonedScene.position.sub(center);
    clonedScene.position.multiplyScalar(scale);
    clonedScene.scale.setScalar(scale);

    camera.position.set(0, 2, 5);
    camera.lookAt(0, 0, 0);
  }, [clonedScene, camera]);

  useEffect(() => {
    if (!clonedScene || !onStatsUpdate) return;

    let vertices = 0;
    let triangles = 0;
    let meshCount = 0;

    clonedScene.traverse((child) => {
      if (child.isMesh && child.geometry) {
        meshCount++;
        const geo = child.geometry;
        if (geo.index) {
          triangles += geo.index.count / 3;
        } else if (geo.attributes.position) {
          triangles += geo.attributes.position.count / 3;
        }
        if (geo.attributes.position) {
          vertices += geo.attributes.position.count;
        }
      }
    });

    onStatsUpdate({ vertices, triangles, meshes: meshCount });
  }, [clonedScene, onStatsUpdate]);

  // Free GPU resources on scene swap / unmount to avoid leaks.
  useEffect(() => {
    return () => {
      clonedScene.traverse((child) => {
        if (child.isMesh) {
          if (child.geometry) child.geometry.dispose();
          if (child.material) {
            const materials = Array.isArray(child.material)
              ? child.material
              : [child.material];
            for (const mat of materials) {
              for (const key of Object.keys(mat)) {
                const value = mat[key];
                if (value && value.isTexture) value.dispose();
              }
              mat.dispose();
            }
          }
        }
      });
      for (const mat of originalMaterials.current.values()) {
        mat.dispose();
      }
      originalMaterials.current.clear();
    };
  }, [clonedScene]);

  useEffect(() => {
    if (!clonedScene || !materialOverrides) return;

    clonedScene.traverse((child) => {
      if (child.isMesh && child.material) {
        if (materialOverrides.color !== undefined) {
          child.material.color = new THREE.Color(materialOverrides.color);
        }
        if (materialOverrides.metalness !== undefined) {
          child.material.metalness = materialOverrides.metalness;
        }
        if (materialOverrides.roughness !== undefined) {
          child.material.roughness = materialOverrides.roughness;
        }
        if (materialOverrides.wireframe !== undefined) {
          child.material.wireframe = materialOverrides.wireframe;
        }
        child.material.needsUpdate = true;
      }
    });
  }, [clonedScene, materialOverrides]);

  useEffect(() => {
    if (!resetCounter) return;

    clonedScene.traverse((child) => {
      if (child.isMesh && child.material) {
        const orig = originalMaterials.current.get(child.uuid);
        if (orig) {
          child.material.copy(orig);
          child.material.needsUpdate = true;
        }
      }
    });
  }, [clonedScene, resetCounter]);

  return (
    <TransformControls ref={transformRef} mode={transformMode}>
      <group ref={(el) => { groupRef.current = el; if (modelRef) modelRef.current = el; }}>
        <primitive object={clonedScene} />
      </group>
    </TransformControls>
  );
}
