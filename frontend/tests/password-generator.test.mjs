import test from 'node:test';
import assert from 'node:assert/strict';
import { generateStrongPassword } from '../src/passwordGenerator.ts';

test('generateStrongPassword returns 16 chars by default with all required classes', () => {
  for (let i = 0; i < 30; i++) {
    const pw = generateStrongPassword();
    assert.equal(pw.length, 16);
    assert.match(pw, /[A-Z]/, 'should include uppercase');
    assert.match(pw, /[a-z]/, 'should include lowercase');
    assert.match(pw, /[0-9]/, 'should include digit');
    assert.match(pw, /[!@#$%&*?_-]/, 'should include symbol');
  }
});

test('generateStrongPassword enforces minimum length of 12 and produces distinct values', () => {
  assert.equal(generateStrongPassword(4).length, 12);
  assert.equal(generateStrongPassword(24).length, 24);
  const samples = new Set(Array.from({ length: 20 }, () => generateStrongPassword()));
  assert.equal(samples.size, 20);
});
