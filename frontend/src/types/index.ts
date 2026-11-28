export interface ModelRanking {
  model_id: string;
  display_name: string;
  search_mode: string;
  is_free_like: boolean;
  pricing_label: string;
  current_return_pct: number;
  return_1d_pct: number | null;
  return_1w_pct: number | null;
  return_1m_pct: number | null;
  kr_return_pct: number | null;
  us_return_pct: number | null;
  composite_score: number | null;
  max_drawdown: number | null;
  win_rate: number | null;
  trade_count: number;
  llm_cost_usd: number;
  trade_fee_cost: number;
  updated_at: string | null;
}

export interface ModelSummary {
  model_id: string;
  display_name: string;
  request_model_id: string;
  is_selected: boolean;
  is_available: boolean;
  api_enabled: boolean;
  is_free_like: boolean;
  pricing_label: string;
  status_note: string | null;
  last_active_at: string | null;
  updated_at: string;
}

export interface OverviewResponse {
  selected_model_count: number;
  model_count: number;
  free_model_count: number;
  available_model_count: number;
  portfolio_count: number;
  combined_initial_cash: number;
  combined_available_cash: number;
  combined_invested_value: number;
  combined_total_equity: number;
  combined_return_pct: number;
  latest_trade_at: string | null;
  latest_snapshot_at: string | null;
}

export interface PortfolioSummary {
  model_id: string;
  market_code: string;
  market_name?: string;
  currency: string;
  initial_cash: number;
  available_cash: number;
  invested_value: number;
  total_equity: number;
  total_realized_pnl: number;
  total_unrealized_pnl: number;
  total_return_pct?: number;
  position_count?: number;
}

export interface PositionSummary {
  model_id: string;
  market_code: string;
  ticker: string;
  instrument_name: string | null;
  quantity: number;
  avg_entry_price: number;
  current_price: number | null;
  market_value: number;
  unrealized_pnl: number;
  unrealized_pnl_pct: number;
  opened_at?: string;
  updated_at?: string;
}

export interface TradeSummary {
  id: number;
  model_id: string;
  market_code: string;
  ticker: string;
  instrument_name: string | null;
  side: 'BUY' | 'SELL' | string;
  quantity: number;
  price: number;
  gross_amount: number;
  commission_amount: number;
  tax_amount: number;
  regulatory_fee_amount: number;
  net_amount: number;
  realized_pnl: number;
  reason: string | null;
  created_at: string;
}

export interface NewsItemSummary {
  title: string;
  summary: string | null;
  source: string | null;
  url: string | null;
  published_at: string | null;
  tickers: string[];
}

export interface LLMDecisionLogSummary {
  id: number;
  created_at: string;
  model_id: string;
  request_model_id?: string;
  market_code: string;
  status: string;
  prompt_tokens: number | null;
  completion_tokens: number | null;
  total_tokens: number | null;
  prompt_text: string | null;
  raw_output_text: string | null;
  parsed_output?: Record<string, unknown> | null;
  error_message: string | null;
}

export interface SnapshotSummary {
  model_id: string;
  market_code: string;
  available_cash: number;
  invested_value: number;
  total_equity: number;
  total_return_pct: number;
  realized_pnl: number;
  unrealized_pnl: number;
  volatility: number;
  sharpe_ratio: number;
  max_drawdown: number;
  win_rate: number;
  profit_factor: number;
  turnover: number;
  avg_holding_hours: number;
  composite_score: number;
  created_at: string;
}

export interface MarketSoundtrack {
  id: string;
  market: 'KR' | 'US';
  market_name: string;
  date: string;
  title: string;
  genre: string;
  bpm: number;
  key: string;
  mood: string | string[];
  audio_url: string;
  duration_sec: number;
  summary: string;
}

export interface SchedulerMarketStatus {
  market_code: string;
  market_timezone: string;
  enabled: boolean;
  in_active_window: boolean;
  is_due: boolean;
  last_status: string | null;
  next_run_at: string | null;
}

export interface SchedulerStatusResponse {
  cadence_minutes: number;
  active_weekdays: number[];
  markets: SchedulerMarketStatus[];
}
