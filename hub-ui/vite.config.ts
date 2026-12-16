/// <reference types="vitest/config" />
import { defineConfig } from 'vite';
import { svelte } from '@sveltejs/vite-plugin-svelte';
import { fileURLToPath } from 'node:url';
import { mountPlugin } from './scripts/logic/mount-plugin.mjs';

const here = (p: string) => fileURLToPath(new URL(p, import.meta.url));

export default defineConfig(({ mode }) => ({
  base: './',
  // shot-lib's startServer sets it: one dev cache per checkout (worktrees share node_modules, so the default folder is
  // shared too); unset (npm run dev, build, vitest) it is Vite's default
  cacheDir: process.env.DJ_VITE_CACHE_DIR || undefined,
  // fake mode only (`npm run dev`, the checkers' startServer()): the build and vitest never see the mount plugin
  plugins: [...(mode === 'fake' ? [mountPlugin()] : []), svelte()],
  resolve: {
    alias: {
      $lib: here('./src/lib'),
      $fixtures: here('../tests/fixtures'),
    },
  },
  build: {
    outDir: '../discjockey/hub/static',
    emptyOutDir: true,
    target: 'safari17',
    sourcemap: false,
  },
  server: {
    port: 5170,
    fs: { allow: ['..'] },
  },
  test: {
    environment: 'node',
    include: ['src/**/*.test.ts', 'scripts/**/*.test.mjs'],
  },
}));
