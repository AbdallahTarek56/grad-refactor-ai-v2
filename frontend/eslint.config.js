import js from '@eslint/js';
import jsxA11y from 'eslint-plugin-jsx-a11y';
import reactHooks from 'eslint-plugin-react-hooks';
import reactRefresh from 'eslint-plugin-react-refresh';
import globals from 'globals';
import tseslint from 'typescript-eslint';

/**
 * Flat ESLint config for the Refactor AI web client.
 *
 * Rules are intentionally strict on the things that break production apps:
 * unused code, implicit `any`, React hook misuse, and accessibility
 * regressions (jsx-a11y). Type-aware linting is not enabled to keep the
 * check fast enough to run on every save.
 */
export default tseslint.config(
  {
    ignores: [
      'dist',
      'coverage',
      'node_modules',
      'src/shared/lib/monaco.ts',
      // Pre-v2 client files preserved by the upstream merge. The v2 client
      // lives under src/app, src/features, src/entities and src/shared.
      'src/App.tsx',
      'src/App.test.tsx',
      'src/api/**',
      'src/hooks/**',
      'src/lib/**',
      'src/state/**',
      'src/components/*.tsx',
      'src/styles/contrast.test.ts',
      'src/test/contractExamples.test.tsx',
      'src/test/contractFields.ts',
      'src/test/contractMirror.test.ts',
      'src/test/e2e.test.ts',
      'src/test/mockServer.ts',
      'src/test/setup.ts',
    ],
  },
  {
    files: ['**/*.{ts,tsx}'],
    extends: [js.configs.recommended, ...tseslint.configs.recommended],
    languageOptions: {
      ecmaVersion: 2023,
      globals: { ...globals.browser, ...globals.es2023 },
    },
    plugins: {
      'react-hooks': reactHooks,
      'react-refresh': reactRefresh,
      'jsx-a11y': jsxA11y,
    },
    rules: {
      ...reactHooks.configs.recommended.rules,
      ...jsxA11y.configs.recommended.rules,
      'react-refresh/only-export-components': ['warn', { allowConstantExport: true }],
      '@typescript-eslint/no-unused-vars': [
        'error',
        { argsIgnorePattern: '^_', varsIgnorePattern: '^_', ignoreRestSiblings: true },
      ],
      '@typescript-eslint/consistent-type-imports': ['error', { prefer: 'type-imports' }],
      '@typescript-eslint/no-explicit-any': 'error',
      'no-console': ['warn', { allow: ['warn', 'error'] }],
      eqeqeq: ['error', 'always'],
      'prefer-const': 'error',
    },
  },
  {
    files: ['**/*.test.ts', '**/*.test.tsx', 'vitest.setup.ts'],
    rules: {
      '@typescript-eslint/no-explicit-any': 'off',
      'no-console': 'off',
    },
  },
  {
    files: ['*.config.ts', '*.config.js'],
    languageOptions: {
      globals: { ...globals.node },
    },
    rules: {
      '@typescript-eslint/no-require-imports': 'off',
    },
  },
);
