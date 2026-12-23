import js from '@eslint/js';
import globals from 'globals';
import reactHooks from 'eslint-plugin-react-hooks';

export default [
  // `.venv` and `__pycache__` are Python build output. They only appear once somebody runs
  // `uv sync` in apps/firebreak, and urllib3 ships a browser worker that ESLint will happily
  // report six errors in.
  {
    ignores: [
      '**/dist/**',
      '**/coverage/**',
      '**/node_modules/**',
      '**/.venv/**',
      '**/__pycache__/**',
    ],
  },
  js.configs.recommended,
  {
    files: [
      'apps/sevline-api/**/*.js',
      'packages/**/*.js',
      // Build-time tooling that lives inside the web workspace but runs in Node.
      'apps/sevline-web/scripts/**/*.mjs',
      '*.js',
    ],
    languageOptions: { globals: globals.node },
  },
  {
    files: ['apps/sevline-web/**/*.{js,jsx}'],
    languageOptions: {
      globals: globals.browser,
      parserOptions: { ecmaFeatures: { jsx: true } },
    },
    plugins: { 'react-hooks': reactHooks },
    rules: reactHooks.configs.recommended.rules,
  },
  {
    // Runs inside mongosh, which provides these.
    files: ['infra/mongo/*.js'],
    languageOptions: {
      globals: { rs: 'readonly', db: 'readonly', sleep: 'readonly', print: 'readonly' },
    },
  },
  {
    rules: {
      'no-unused-vars': ['error', { argsIgnorePattern: '^_' }],
    },
  },
];
