/// <reference types="vitest/config" />
import { defineConfig } from 'vite';
import { svelte } from '@sveltejs/vite-plugin-svelte';
import { fileURLToPath } from 'node:url';
import { mountPlugin } from './scripts/logic/mount-plugin.mjs';

const here = (p: string) => fileURLToPath(new URL(p, import.meta.url));

export default defineConfig(({ mode }) => ({
  base: './',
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
