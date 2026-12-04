import { describe, expect, it } from 'vitest'
import { LANGUAGES } from '../shared/contract'
import { defaultStrings, errorMessages, messageFor, pratiFor, setActiveLanguage, stringsFor } from './strings'
import { hi } from './strings.hi'
import { ml } from './strings.ml'
import { pratiEn } from './strings.prati'

describe('languages', () => {
  it('every offered language has all window texts, error messages and Prati texts', () => {
    for (const [code, pack] of [['hi', hi], ['ml', ml]] as const) {
      expect(Object.keys(pack.strings).sort(), code).toEqual(Object.keys(defaultStrings).sort())
      expect(Object.keys(pack.errors).sort(), code).toEqual(Object.keys(errorMessages).sort())
      expect(Object.keys(pack.prati).sort(), code).toEqual(Object.keys(pratiEn).sort())
      for (const [k, v] of Object.entries(pack.strings)) expect(v.trim(), `${code}.${k}`).not.toBe('')
    }
    expect(LANGUAGES.map((l) => l.code)).toEqual(['en', 'hi', 'ml'])
  })
  it('keeps placeholders in every translation', () => {
    for (const [code, pack] of [['hi', hi], ['ml', ml]] as const) {
      for (const [k, en] of Object.entries(defaultStrings)) {
        const want = (en.match(/\{[a-z]+\}/g) ?? []).sort()
        expect((pack.strings[k as keyof typeof defaultStrings].match(/\{[a-z]+\}/g) ?? []).sort(), `${code}.${k}`).toEqual(want)
      }
    }
  })
  it('falls back to English for an unknown language and speaks the active language for error codes', () => {
    expect(stringsFor('xx')).toBe(defaultStrings)
    expect(pratiFor('xx')['action.save']).toBe('Save')
    setActiveLanguage('hi')
    expect(messageFor('not_found')).toBe(hi.errors.not_found)
    expect(messageFor('not_found', 'en')).toBe(errorMessages.not_found)
    expect(messageFor('no_such_code')).toBe(hi.fallback)
    setActiveLanguage('xx')
    expect(messageFor('not_found')).toBe(errorMessages.not_found)
  })
})
