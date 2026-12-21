import { useEffect, useRef, useState } from 'react';

const WIDE_TOOLBAR_QUERY = '(min-width: 1200px)';
const TOOLBAR_HEIGHT_VAR = '--sticky-toolbar-height';
const DOCK_HEIGHT_VAR = '--sticky-dock-height';

export function useStickyToolbar<T extends HTMLElement = HTMLDivElement>() {
  const toolbarRef = useRef<T>(null);
  const [isStuck, setIsStuck] = useState(false);

  useEffect(() => {
    const el = toolbarRef.current;
    const root = document.documentElement;
    if (!el || typeof window === 'undefined') {
      root.style.setProperty(TOOLBAR_HEIGHT_VAR, '0px');
      setIsStuck(false);
      return;
    }

    const mediaQuery = window.matchMedia(WIDE_TOOLBAR_QUERY);

    const updateStuck = () => {
      if (!mediaQuery.matches) {
        setIsStuck(false);
        return;
      }
      const dockRaw = getComputedStyle(root).getPropertyValue(DOCK_HEIGHT_VAR);
      const dockHeight = Number.parseFloat(dockRaw) || 0;
      const top = el.getBoundingClientRect().top;
      setIsStuck(top <= dockHeight + 1);
    };

    const updateMetrics = () => {
      if (!mediaQuery.matches) {
        root.style.setProperty(TOOLBAR_HEIGHT_VAR, '0px');
        setIsStuck(false);
        return;
      }
      const height = Math.floor(el.getBoundingClientRect().height);
      root.style.setProperty(TOOLBAR_HEIGHT_VAR, `${Math.max(0, height)}px`);
      updateStuck();
    };

    updateMetrics();

    const handleMediaChange = () => updateMetrics();
    mediaQuery.addEventListener('change', handleMediaChange);
    window.addEventListener('resize', updateMetrics, { passive: true });
    window.addEventListener('scroll', updateStuck, { passive: true });

    let observer: ResizeObserver | null = null;
    if (typeof ResizeObserver !== 'undefined') {
      observer = new ResizeObserver(() => {
        updateMetrics();
      });
      observer.observe(el);
    }

    return () => {
      observer?.disconnect();
      mediaQuery.removeEventListener('change', handleMediaChange);
      window.removeEventListener('resize', updateMetrics);
      window.removeEventListener('scroll', updateStuck);
      root.style.setProperty(TOOLBAR_HEIGHT_VAR, '0px');
    };
  }, []);

  return { toolbarRef, isStuck };
}
