import React, { Suspense, useEffect, useRef } from "react";
import { Outlet, useLocation } from "react-router-dom";
import Lenis from "lenis";
import { PublicNavbar } from "./Navbar";
import { PublicFooter } from "./Footer";
import { ErrorBoundary } from "../common/ErrorBoundary";

export const PublicLayout = () => {
  const location = useLocation();
  const lenisRef = useRef(null);

  useEffect(() => {
    const lenis = new Lenis({
      lerp: 0.1,
      duration: 1.1,
      smoothWheel: true,
      syncTouch: false,
    });
    lenisRef.current = lenis;

    let rafId = 0;
    let isDestroyed = false;
    function raf(time) {
      if (isDestroyed) return;
      lenis.raf(time);
      rafId = requestAnimationFrame(raf);
    }
    rafId = requestAnimationFrame(raf);

    return () => {
      isDestroyed = true;
      cancelAnimationFrame(rafId);
      lenis.destroy();
      lenisRef.current = null;
      document.documentElement.classList.remove("lenis", "lenis-smooth", "lenis-stopped", "lenis-scrolling");
    };
  }, []);

  useEffect(() => {
    if (lenisRef.current) {
      lenisRef.current.start();
      lenisRef.current.scrollTo(0, { immediate: true });
      lenisRef.current.resize();
    } else {
      window.scrollTo(0, 0);
    }
  }, [location.pathname]);

  return (
    <div className="min-h-screen flex flex-col bg-slate-50 selection:bg-indigo-500 selection:text-white">
      <PublicNavbar />
      <main className="flex-1">
        <ErrorBoundary resetKey={location.pathname}>
          <Suspense
            fallback={
              <div className="flex items-center justify-center min-h-[50vh] p-6 text-xs text-slate-500">
                Loading page...
              </div>
            }
          >
            <Outlet />
          </Suspense>
        </ErrorBoundary>
      </main>
      <PublicFooter />
    </div>
  );
};

export default PublicLayout;
