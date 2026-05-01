export interface LookupDefinition {
  pos: string
  meaning: string
}

export interface LookupCollocation {
  phrase: string
  meaning: string
}

export interface LookupExample {
  en: string
  cn: string
}

export interface LookupResult {
  phrase: string
  phonetic: string
  definitions: LookupDefinition[]
  collocations: LookupCollocation[]
  examples: LookupExample[]
  note: string
}
