import commonjs from '@rollup/plugin-commonjs';
import json from '@rollup/plugin-json';
import nodeResolve from '@rollup/plugin-node-resolve';
import typescript from '@rollup/plugin-typescript';
import css from 'rollup-plugin-import-css';

export default {
  input: 'src/index.tsx',
  output: {
    file: 'dist/index.js',
    format: 'iife',
    name: 'switchdeck',
    globals: {
      react: 'React',
      'react-dom': 'ReactDOM',
      'decky-frontend-lib': 'decky_frontend_lib',
    },
  },
  external: ['react', 'react-dom', 'decky-frontend-lib'],
  plugins: [
    commonjs(),
    json(),
    nodeResolve({ browser: true }),
    typescript({ tsconfig: './tsconfig.json' }),
    css(),
  ],
};
