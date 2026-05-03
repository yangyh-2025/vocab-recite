import { Typography } from 'antd'
import { SoundOutlined } from '@ant-design/icons'
import type { LookupResult } from '../types'
import {
  playWordAudio as cachedPlayWordAudio,
  playTextAudio as cachedPlayTextAudio,
} from '../services/audioCache'

const { Text } = Typography

const INFLECTION_LABELS: Record<string, string> = {
  third_person: '第三人称单数',
  past_tense: '过去式',
  past_participle: '过去分词',
  present_participle: '现在分词',
  plural: '复数',
  comparative: '比较级',
  superlative: '最高级',
}

const ROOT_TYPE_LABELS: Record<string, string> = {
  prefix: '前缀',
  root: '词根',
  suffix: '后缀',
}

interface ChipProps {
  phrase: string
  label?: React.ReactNode
  onJump?: (phrase: string) => void
  variant?: 'default' | 'syn' | 'ant' | 'cognate' | 'root' | 'inflection'
}

function Chip({ phrase, label, onJump, variant = 'default' }: ChipProps) {
  const palette: Record<NonNullable<ChipProps['variant']>, string> = {
    default: 'bg-[#F2F2F7] hover:bg-[rgba(0,122,255,0.1)] hover:text-[var(--apple-blue)]',
    syn: 'bg-[rgba(52,199,89,0.1)] hover:bg-[rgba(52,199,89,0.2)] text-[var(--apple-green)]',
    ant: 'bg-[rgba(255,59,48,0.08)] hover:bg-[rgba(255,59,48,0.18)] text-[var(--apple-red)]',
    cognate: 'bg-[rgba(0,122,255,0.08)] hover:bg-[rgba(0,122,255,0.18)] text-[var(--apple-blue)]',
    root: 'bg-[rgba(175,82,222,0.08)] hover:bg-[rgba(175,82,222,0.18)] text-[#AF52DE]',
    inflection: 'bg-[#F2F2F7] hover:bg-[rgba(0,122,255,0.1)] hover:text-[var(--apple-blue)]',
  }
  return (
    <button
      type="button"
      onClick={onJump ? () => onJump(phrase) : undefined}
      className={`rounded-lg px-2.5 py-1 text-sm font-medium transition-colors ${palette[variant]} ${
        !onJump ? 'cursor-default' : ''
      }`}
    >
      {label ?? phrase}
    </button>
  )
}

interface WordDetailCardProps {
  result: LookupResult
  onJumpPhrase?: (phrase: string) => void
  /** When true, hides the top header (word + phonetic + audio) — useful when
   * the parent already shows it (e.g. in the study card). */
  hideHeader?: boolean
}

export default function WordDetailCard({
  result,
  onJumpPhrase,
  hideHeader = false,
}: WordDetailCardProps) {
  const word = result.phrase

  const playTextAudio = (text: string) => {
    void cachedPlayTextAudio(text)
  }

  const playWordAudio = () => {
    if (!word) return
    void cachedPlayWordAudio(word)
  }

  const inflectionEntries = result.inflections
    ? Object.entries(result.inflections).filter(
        ([, v]) => typeof v === 'string' && v.trim().length > 0,
      )
    : []
  const showInflections = result.is_base_form !== false && inflectionEntries.length > 0
  const showMorphHint =
    result.is_base_form === false && !!result.base_form && !!result.morph_relation

  return (
    <div className="space-y-4">
      {!hideHeader && (
        <div className="flex items-start justify-between gap-4 rounded-2xl bg-[var(--apple-card-bg)] p-5 shadow-[var(--apple-shadow-md)]">
          <div className="min-w-0 flex-1">
            <h2 className="text-[26px] font-semibold leading-tight tracking-tight text-[var(--apple-text)]">
              {word}
            </h2>
            {result.phonetic && (
              <span className="mt-1 inline-block text-base italic text-[var(--apple-text-secondary)]">
                {result.phonetic}
              </span>
            )}
          </div>
          <button
            type="button"
            onClick={playWordAudio}
            className="flex h-10 w-10 items-center justify-center rounded-full text-[var(--apple-text)] hover:bg-[#F2F2F7]"
            title="播放发音"
          >
            <SoundOutlined style={{ fontSize: 20 }} />
          </button>
        </div>
      )}

      {showMorphHint && (
        <div className="flex flex-wrap items-center gap-2 rounded-2xl bg-[rgba(0,122,255,0.06)] px-4 py-2.5 text-sm text-[var(--apple-text)]">
          <span>
            「{word}」是「{result.base_form}」的{result.morph_relation}：
          </span>
          <Chip phrase={result.base_form!} onJump={onJumpPhrase} variant="cognate" />
        </div>
      )}

      <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
        <div className="space-y-4">
          {result.definitions && result.definitions.length > 0 && (
            <div className="rounded-2xl bg-[var(--apple-card-bg)] p-4 shadow-[var(--apple-shadow-md)]">
              <Text
                strong
                className="mb-2.5 block text-xs font-semibold uppercase tracking-widest text-[var(--apple-text-secondary)]"
              >
                释义
              </Text>
              <div className="space-y-2">
                {result.definitions.map((d, i) => (
                  <div key={i} className="flex items-start gap-2">
                    <span className="mt-0.5 shrink-0 rounded-md bg-[#F2F2F7] px-2 py-0.5 text-xs font-semibold text-[var(--apple-text-secondary)]">
                      {d.pos}
                    </span>
                    <Text className="text-[15px] leading-relaxed">{d.meaning}</Text>
                  </div>
                ))}
              </div>
            </div>
          )}

          {showInflections && (
            <div className="rounded-2xl bg-[var(--apple-card-bg)] p-4 shadow-[var(--apple-shadow-md)]">
              <Text
                strong
                className="mb-2.5 block text-xs font-semibold uppercase tracking-widest text-[var(--apple-text-secondary)]"
              >
                词形变化
              </Text>
              <div className="flex flex-wrap gap-2">
                {inflectionEntries.map(([key, value]) => (
                  <Chip
                    key={key}
                    phrase={value as string}
                    onJump={onJumpPhrase}
                    variant="inflection"
                    label={
                      <span className="inline-flex items-center gap-1.5">
                        <span className="text-xs text-[var(--apple-text-tertiary)]">
                          {INFLECTION_LABELS[key] || key}
                        </span>
                        <span className="font-medium text-[var(--apple-text)]">
                          {value}
                        </span>
                      </span>
                    }
                  />
                ))}
              </div>
            </div>
          )}

          {result.collocations && result.collocations.length > 0 && (
            <div className="rounded-2xl bg-[var(--apple-card-bg)] p-4 shadow-[var(--apple-shadow-md)]">
              <Text
                strong
                className="mb-2.5 block text-xs font-semibold uppercase tracking-widest text-[var(--apple-text-secondary)]"
              >
                常用搭配
              </Text>
              <div className="flex flex-wrap gap-2">
                {result.collocations.map((c, i) => (
                  <Chip
                    key={i}
                    phrase={c.phrase}
                    onJump={onJumpPhrase}
                    label={
                      <span className="inline-flex items-center gap-1.5">
                        <span className="font-medium text-[var(--apple-text)]">{c.phrase}</span>
                        <span className="text-[var(--apple-text-secondary)]">{c.meaning}</span>
                      </span>
                    }
                  />
                ))}
              </div>
            </div>
          )}

          {result.roots && result.roots.length > 0 && (
            <div className="rounded-2xl bg-[var(--apple-card-bg)] p-4 shadow-[var(--apple-shadow-md)]">
              <Text
                strong
                className="mb-2.5 block text-xs font-semibold uppercase tracking-widest text-[var(--apple-text-secondary)]"
              >
                词根词缀
              </Text>
              <div className="flex flex-wrap gap-2">
                {result.roots.map((r, i) => (
                  <Chip
                    key={i}
                    phrase={r.part}
                    onJump={onJumpPhrase}
                    variant="root"
                    label={
                      <span className="inline-flex items-center gap-1.5">
                        <span className="font-semibold">{r.part}</span>
                        <span className="text-xs text-[var(--apple-text-secondary)]">
                          {ROOT_TYPE_LABELS[r.type] || r.type} · {r.meaning}
                        </span>
                      </span>
                    }
                  />
                ))}
              </div>
            </div>
          )}
        </div>

        <div className="space-y-4">
          {((result.synonyms && result.synonyms.length > 0) ||
            (result.antonyms && result.antonyms.length > 0)) && (
            <div className="rounded-2xl bg-[var(--apple-card-bg)] p-4 shadow-[var(--apple-shadow-md)]">
              <Text
                strong
                className="mb-2.5 block text-xs font-semibold uppercase tracking-widest text-[var(--apple-text-secondary)]"
              >
                近义 / 反义
              </Text>
              {result.synonyms && result.synonyms.length > 0 && (
                <div className="mb-3">
                  <div className="mb-1.5 text-xs text-[var(--apple-text-secondary)]">近义词</div>
                  <div className="flex flex-wrap gap-2">
                    {result.synonyms.map((s) => (
                      <Chip key={s} phrase={s} onJump={onJumpPhrase} variant="syn" />
                    ))}
                  </div>
                </div>
              )}
              {result.antonyms && result.antonyms.length > 0 && (
                <div>
                  <div className="mb-1.5 text-xs text-[var(--apple-text-secondary)]">反义词</div>
                  <div className="flex flex-wrap gap-2">
                    {result.antonyms.map((a) => (
                      <Chip key={a} phrase={a} onJump={onJumpPhrase} variant="ant" />
                    ))}
                  </div>
                </div>
              )}
            </div>
          )}

          {result.cognates && result.cognates.length > 0 && (
            <div className="rounded-2xl bg-[var(--apple-card-bg)] p-4 shadow-[var(--apple-shadow-md)]">
              <Text
                strong
                className="mb-2.5 block text-xs font-semibold uppercase tracking-widest text-[var(--apple-text-secondary)]"
              >
                同源词
              </Text>
              <div className="flex flex-wrap gap-2">
                {result.cognates.map((c) => (
                  <Chip key={c} phrase={c} onJump={onJumpPhrase} variant="cognate" />
                ))}
              </div>
            </div>
          )}

          {result.examples && result.examples.length > 0 && (
            <div className="rounded-2xl bg-[var(--apple-card-bg)] p-4 shadow-[var(--apple-shadow-md)]">
              <Text
                strong
                className="mb-2.5 block text-xs font-semibold uppercase tracking-widest text-[var(--apple-text-secondary)]"
              >
                例句
              </Text>
              <div className="space-y-3">
                {result.examples.map((ex, i) => (
                  <div
                    key={i}
                    className="group relative rounded-xl border-l-[3px] border-[var(--apple-blue)] bg-[#F9F9FB] px-4 py-3"
                  >
                    <button
                      type="button"
                      onClick={() => playTextAudio(ex.en)}
                      className="absolute right-2 top-2 flex h-7 w-7 items-center justify-center rounded-full text-[var(--apple-text-secondary)] hover:bg-white hover:text-[var(--apple-blue)]"
                      title="播放例句"
                    >
                      <SoundOutlined />
                    </button>
                    <Text className="block pr-8 text-sm leading-relaxed text-[var(--apple-text)]">
                      {ex.en}
                    </Text>
                    <Text className="mt-1 block text-sm leading-relaxed text-[var(--apple-text-secondary)]">
                      {ex.cn}
                    </Text>
                  </div>
                ))}
              </div>
            </div>
          )}

          {result.note && (
            <div className="rounded-2xl bg-[rgba(255,149,0,0.06)] px-4 py-3">
              <Text className="block text-sm leading-relaxed text-[var(--apple-text)]">
                {result.note}
              </Text>
            </div>
          )}
        </div>
      </div>
    </div>
  )
}
