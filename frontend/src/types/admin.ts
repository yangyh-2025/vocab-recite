// Shared admin types

export interface DashboardMetrics {
  users_total: number;
  users_today: number;
  members_active: number;
  dau: number;
  wau: number;
  mau: number;
  lookups_today: number;
  articles_today: number;
  redemptions_today: number;
  redemptions_total: number;
  code_active_total: number;
}

export interface AdminLLMSettings {
  llm_api_key?: string;
  llm_base_url?: string;
  llm_model?: string;
  tts_api_key?: string;
  tts_base_url?: string;
  tts_model?: string;
  tts_voice?: string;
}

export interface AdminEmailSettings {
  smtp_host?: string;
  smtp_port?: number;
  smtp_user?: string;
  smtp_password?: string;
  smtp_password_set?: boolean;
  smtp_from?: string;
  smtp_from_name?: string;
  smtp_use_tls?: boolean;
}

export interface CaptchaSettings {
  enabled: boolean;
}

export type ActivationCodeValueType = 'days' | 'points';

export interface ActivationCodeOut {
  id: number;
  code: string;
  type: 'reusable' | 'onetime';
  days: number;
  max_uses?: number | null;
  used_count: number;
  active: boolean;
  batch_id?: string | null;
  description?: string | null;
  created_at?: string;
  value_type?: ActivationCodeValueType;
  points?: number;
}

export interface ActivationCodeCreate {
  code: string;
  days?: number;
  max_uses?: number | null;
  description?: string | null;
  value_type?: ActivationCodeValueType;
  points?: number;
}

export interface ActivationCodeBatchCreate {
  days?: number;
  quantity: number;
  description?: string | null;
  value_type?: ActivationCodeValueType;
  points?: number;
}

export interface ActivationCodeBatchResult {
  batch_id: string;
  codes: ActivationCodeOut[];
  // Local-only flag (filled by frontend after submit) so the batch result
  // modal can render days vs points labels — backend returns just strings.
  value_type?: ActivationCodeValueType;
  face_value?: number;
}

export interface ActivationCodeUpdate {
  active?: boolean;
  description?: string | null;
}

export interface AdminUserOut {
  id: number;
  username: string;
  email?: string | null;
  phone?: string | null;
  member_until?: string | null;
  created_at?: string | null;
  deleted_at?: string | null;
  is_banned?: boolean;
}

export interface TTSVoiceOption {
  id: string;
  name: string;
  lang: string;
  gender: string;
}

export const TTS_VOICES: TTSVoiceOption[] = [
  { id: 'mimo_default', name: 'MiMo-默认', lang: '中文', gender: '女性' },
  { id: '冰糖', name: '冰糖', lang: '中文', gender: '女性' },
  { id: '茉莉', name: '茉莉', lang: '中文', gender: '女性' },
  { id: '苏打', name: '苏打', lang: '中文', gender: '男性' },
  { id: '白桦', name: '白桦', lang: '中文', gender: '男性' },
  { id: 'Mia', name: 'Mia', lang: '英文', gender: '女性' },
  { id: 'Chloe', name: 'Chloe', lang: '英文', gender: '女性' },
  { id: 'Milo', name: 'Milo', lang: '英文', gender: '男性' },
  { id: 'Dean', name: 'Dean', lang: '英文', gender: '男性' },
];

// Agent V3 admin types

export interface AgentRunOut {
  id: number;
  user_id: number;
  username?: string | null;
  plan_date: string;
  status: string;
  priority: string;
  words_ready_at?: string | null;
  article_ready_at?: string | null;
  audio_ready_at?: string | null;
  complete_at?: string | null;
  article_id?: number | null;
  llm_model?: string | null;
  llm_tokens: number;
  tts_chars: number;
  degraded: number;
  degrade_reason?: string | null;
  error?: string | null;
  created_at: string;
  generator_version?: string | null;
}

export interface AgentBudgetPlatform {
  stat_date: string;
  llm_tokens: number;
  tts_chars: number;
  llm_limit: number;
  tts_limit: number;
  run_count: number;
  fail_count: number;
  updated_at: string;
}

export interface AgentBudgetUser {
  user_id: number;
  username?: string | null;
  llm_tokens: number;
  tts_chars: number;
  run_count: number;
  spend_score: number;
}

export interface AgentBudgetResponse {
  stat_date: string;
  platform: AgentBudgetPlatform | null;
  top_spenders: AgentBudgetUser[];
}

export interface AgentJobSnapshot {
  job_id?: string | null;
  user_id?: number | null;
  plan_date?: string | null;
  priority?: string | null;
  status?: string | null;
  flags?: Record<string, any>;
  error?: string | null;
}

export interface AgentJobsCurrentResponse {
  queue_lengths: Record<string, number>;
  in_flight: AgentJobSnapshot[];
}
