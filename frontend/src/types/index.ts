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

export interface LookupRoot {
  part: string
  type: string
  meaning: string
}

export interface LookupInflections {
  third_person?: string
  past_tense?: string
  past_participle?: string
  present_participle?: string
  plural?: string
  comparative?: string
  superlative?: string
}

export interface LookupResult {
  phrase: string
  phonetic?: string
  is_base_form?: boolean
  base_form?: string
  morph_relation?: string
  definitions?: LookupDefinition[]
  inflections?: LookupInflections
  synonyms?: string[]
  antonyms?: string[]
  roots?: LookupRoot[]
  cognates?: string[]
  collocations?: LookupCollocation[]
  examples?: LookupExample[]
  note?: string
}

// ---------------------------------------------------------------------------
// Word books / SRS (背单词)
// ---------------------------------------------------------------------------

export interface WordBook {
  id: number
  name: string
  description?: string | null
  cover_emoji: string
  word_count: number
  is_active: boolean
  sort_order: number
  created_at: string
  updated_at?: string | null
}

export interface WordBookEntry {
  id: number
  word: string
  order_index: number
}

export interface StudyPlan {
  id: number
  user_id: number
  book_id: number
  book_name: string
  total_days: number
  words_per_day: number
  start_date: string
  is_active: boolean
  completed_at?: string | null
  created_at: string
}

export interface StudyCard {
  id: number
  word: string
  status: number          // 0=new, 1=learning, 2=review, 3=mastered
  ease_factor: number
  interval_days: number
  repetitions: number
  last_rating?: number | null
  next_due_date?: string | null
  is_new: boolean
}

export interface StudyQueue {
  plan: StudyPlan | null
  review_cards: StudyCard[]
  new_cards: StudyCard[]
  completed_today: number
  target_today: number
}

export interface ReviewSubmitResponse {
  card_id: number
  next_due_date: string
  interval_days: number
  repetitions: number
  status: number
}

export interface StudyStats {
  total_words: number
  new_words: number
  learning_words: number
  review_words: number
  mastered_words: number
  studied_today: number
  target_today: number
  streak_days: number
  total_sessions: number
  total_minutes: number
}

export interface StudySession {
  session_date: string
  new_count: number
  review_count: number
  known_count: number
  fuzzy_count: number
  unknown_count: number
  duration_seconds: number
}

export interface StudyProgress {
  plan: StudyPlan | null
  stats: StudyStats
  recent_sessions: StudySession[]
}

export interface WordBookEntriesAddResult {
  added: number
  skipped: number
  total: number
}
