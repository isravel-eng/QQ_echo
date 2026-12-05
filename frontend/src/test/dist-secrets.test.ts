import { existsSync, readdirSync, readFileSync, statSync } from 'node:fs';
import path from 'node:path';
import { describe, expect, it } from 'vitest';

const DIST_DIR = path.resolve(process.cwd(), 'dist');

const FORBIDDEN_PATTERNS = [
  'ADAPTION_API_KEY',
  'pt_live_',
  'ADAPTION_MCP_CLIENT_SECRET',
  'ADAPTION_MCP_TOKEN_ENCRYPTION_KEY',
  'GEMINI_API_KEY',
  'JWT_SECRET',
  'DATABASE_URL',
  'WEBHOOK_SECRET',
  'echo_dev_password',
] as const;

const isExplicitDistRun = process.argv.some((arg) => arg.includes('dist-secrets'));

function collectFiles(dir: string): string[] {
  const results: string[] = [];
  for (const entry of readdirSync(dir)) {
    const fullPath = path.join(dir, entry);
    const stat = statSync(fullPath);
    if (stat.isDirectory()) {
      results.push(...collectFiles(fullPath));
    } else if (/\.(js|mjs|cjs|css|html|json|map|txt)$/i.test(entry)) {
      results.push(fullPath);
    }
  }
  return results;
}

describe('Build artifact secret scan (frontend/dist)', () => {
  it.skipIf(!isExplicitDistRun && !existsSync(DIST_DIR))(
    'contains built assets and zero leaked secret identifiers or passwords',
    () => {
      expect(
        existsSync(DIST_DIR),
        'frontend/dist does not exist — run `npm.cmd run build` before running dist secret scan',
      ).toBe(true);

      const files = collectFiles(DIST_DIR);
      expect(files.length).toBeGreaterThan(0);

      const violations: Array<{ file: string; pattern: string }> = [];

      for (const file of files) {
        const content = readFileSync(file, 'utf8');
        for (const pattern of FORBIDDEN_PATTERNS) {
          if (content.includes(pattern)) {
            violations.push({
              file: path.relative(DIST_DIR, file),
              pattern,
            });
          }
        }
      }

      expect(violations).toEqual([]);
    },
  );
});
