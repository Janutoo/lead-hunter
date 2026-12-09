export type WebsiteStatus =
  | "WEBSITE_FOUND"
  | "NO_WEBSITE_DISCOVERED"
  | "SOCIAL_MEDIA_ONLY"
  | "DIRECTORY_ONLY"
  | "WEBSITE_NEEDS_REVIEW"
  | "INSUFFICIENT_DATA"
  | "NOT_CHECKED";

export type EvidenceLevel = "none" | "sources" | "probe" | "search" | "manual";

export type LeadStatus =
  | "NOWY"
  | "DO_SPRAWDZENIA"
  | "WARTO_SKONTAKTOWAC"
  | "WIADOMOSC_PRZYGOTOWANA"
  | "SKONTAKTOWANO"
  | "ODPOWIEDZIAL"
  | "ZAINTERESOWANY"
  | "NIEZAINTERESOWANY"
  | "KLIENT"
  | "NIE_KONTAKTOWAC";

export type WebsiteStateKey =
  | "confirmed"
  | "likely"
  | "not_found"
  | "dead"
  | "social_only"
  | "needs_review"
  | "not_checked";

export interface WebsiteState {
  key: WebsiteStateKey;
  label: string;
  tone: "site" | "check" | "opportunity" | "neutral";
  detail: string | null;
}

export type Opportunity = "new_site" | "redesign" | "insufficient" | "none";
export type ManualVerdict = "has_site" | "no_site" | "social_only";

export interface Coverage {
  sources: { done: boolean; providers: string[] };
  probe: { done: boolean; at: string | null };
  google: { done: boolean; at: string | null; stored: false };
  brave: { done: boolean; at: string | null };
  manual: {
    done: boolean;
    verdict: ManualVerdict | null;
    source: string | null;
    source_label: string | null;
    at: string | null;
    note: string | null;
  };
}

export interface Lead {
  id: string;
  name: string;
  country: string;
  city: string | null;
  location_key: string | null;
  region: string | null;
  address: string | null;
  industry_key: string | null;
  industry: string | null;
  phone_e164: string | null;
  phone_display: string | null;
  phone_type: string | null;
  website_status: WebsiteStatus;
  website_status_label: string;
  website_url: string | null;
  website_dead: boolean;
  website_review_reason: "likely" | "dead" | "unchecked" | null;
  website_reason: string | null;
  website_state: WebsiteState;
  opportunity_type: Opportunity | null;
  opportunity_label: string | null;
  coverage: Coverage;
  manual_verdict: ManualVerdict | null;
  website_found_confidence: number | null;
  absence_evidence_level: EvidenceLevel | null;
  absence_evidence_label: string | null;
  confidence_label: string;
  socials: Record<string, string>;
  lead_score: number | null;
  lead_score_band: string | null;
  lead_status: LeadStatus;
  lead_status_label: string;
  providers: string[];
  is_chain: boolean;
  reviews_count: number | null;
  rating: number | null;
  first_seen_at: string | null;
  updated_at: string | null;
  source_url: string | null;
  maps_url: string | null;
  whatsapp_available: boolean;
  whatsapp_url: string | null;
  tourism_location: boolean;
}

export interface LeadDetail extends Lead {
  postcode: string | null;
  lat: number | null;
  lon: number | null;
  phones: { e164: string; national: string; type: string; source: string; raw: string }[];
  urls: { url: string; host: string; kind: string; free_builder: boolean; network: string | null; source: string }[];
  opening_hours: string | null;
  brand: string | null;
  categories: string[];
  field_sources: Record<string, string>;
  overture_confidence: number | null;
  notes: string | null;
  website_evidence: string[];
  website_checked_at: string | null;
  website_free_builder: boolean;
  lead_score_breakdown: { key: string; points: number; text: string }[];
  lead_score_explanation: string | null;
  google_place_id: string | null;
  legal_note: string | null;
  suggested_languages: string[];
  sources: {
    provider: string;
    provider_id: string;
    name: string;
    license: string | null;
    fetched_at: string;
    datasets: string[];
    source_url: string | null;
  }[];
  website_checks: {
    method: string;
    url: string | null;
    final_url: string | null;
    outcome: string;
    http_status: number | null;
    title: string | null;
    checked_at: string;
  }[];
  activities: { type: string; payload: Record<string, unknown>; ts: string }[];
  drafts: {
    id: number;
    language: string;
    body: string;
    provider: string;
    model: string | null;
    edited: boolean;
    created_at: string;
  }[];
  duplicate_candidates: { id: number; other_id: string; other_name: string; reason: string; score: number }[];
}

export interface Paged<T> {
  total: number;
  page: number;
  page_size: number;
  items: T[];
}

export interface JobUnit {
  location_key: string;
  location: string;
  industry_key: string;
  industry: string;
  provider: string;
  status: string;
  found: number;
  new: number;
  updated: number;
  note: string | null;
}

export interface Job {
  id: string;
  kind: string;
  status: "queued" | "running" | "cancelling" | "cancelled" | "completed" | "partial" | "failed";
  phase: string | null;
  params: {
    country: string;
    locations: string[];
    industries: string[];
    max_results: number;
    radius_m: number | null;
    smart: boolean;
  };
  country_label: string;
  location_labels: string[];
  industry_labels: string[];
  counters: Record<string, number>;
  summary: Metrics & { unique_found?: number; not_selected?: number; limit_reached?: boolean; new?: number; duplicates_merged?: number };
  current_provider: string | null;
  current_location: string | null;
  cancel_requested: boolean;
  error: string | null;
  created_at: string | null;
  started_at: string | null;
  finished_at: string | null;
  parent_job_id: string | null;
  schedule_id: number | null;
  units?: JobUnit[];
  events?: { ts: string; level: string; message: string }[];
}

export interface Metrics {
  discovered: number;
  valid_phone: number;
  website_verified: number;
  no_site_discovered: number;
  no_site_by_evidence: Record<string, number>;
  social_only: number;
  needs_review: number;
  actionable_high: number;
  chains: number;
  status_breakdown: Record<string, number>;
}

export interface Catalog {
  countries: {
    code: string;
    name: string;
    name_local: string;
    message_languages: string[];
    legal_note: string | null;
    locations: { key: string; name: string; region: string | null; radius_m: number; priority: boolean }[];
  }[];
  industry_groups: {
    key: string;
    label: string;
    industries: { key: string; label: string; approximate: boolean; note: string | null }[];
  }[];
  website_statuses: { key: WebsiteStatus; label: string }[];
  lead_statuses: { key: LeadStatus; label: string }[];
  evidence_levels: { key: EvidenceLevel; label: string }[];
  languages: { key: string; label: string }[];
  template_languages: string[];
  capabilities: {
    reviews: boolean;
    reviews_note: string;
    brave: boolean;
    google_live: boolean;
    google_bulk_max: number;
    ai: boolean;
    sheets: boolean;
  };
}

export interface Stats {
  metrics: Metrics;
  open_duplicates: number;
  by_country: Record<string, number>;
  new_last_7_days: number;
  contacted: number;
  queues: { contact: number; verify: number; running_jobs: number };
  top_leads: Lead[];
  verify_leads: Lead[];
  latest_leads: Lead[];
  recent_jobs: Job[];
}

export interface GoogleCandidate {
  place_id: string;
  name: string;
  address: string | null;
  maps_url: string | null;
  business_status: string | null;
  distance_m: number | null;
  name_similarity: number;
  score: number;
  type_conflict: boolean;
  reasons: string[];
}

export interface GoogleWebsite {
  kind: "none" | "social" | "directory" | "official";
  verdict: "none" | "profile" | "confirmed" | "likely" | "dead" | "unchecked";
  text: string;
  url?: string;
  host?: string;
  outcome?: string;
  title?: string | null;
  name_match?: boolean;
  phone_match?: boolean;
  city_match?: boolean;
}

/** Live Google result: shown once, never stored (only place_id is kept). */
export interface GoogleCheck {
  attribution: string;
  decision: "confident" | "ambiguous" | "none" | "picked" | "stored" | null;
  candidates: GoogleCandidate[];
  place: { maps_url: string | null; business_status: string | null; phone: string | null; phone_match: boolean } | null;
  website: GoogleWebsite | null;
  quota: GoogleQuota;
  lead?: Lead;
}

export interface GoogleQuota {
  enabled: boolean;
  bulk_max: number;
  est_cost_usd: number;
  sku: Record<
    string,
    { label: string; used: number; cap: number; remaining: number; free_per_month: number; needed: number; est_cost_usd: number }
  >;
}

export interface UrlCheckResult {
  url: string;
  final_url?: string | null;
  host?: string;
  kind: string;
  outcome: string | null;
  text: string;
  alive: boolean;
  confirmed?: boolean;
  title?: string | null;
  name_match?: boolean;
  phone_match?: boolean;
  city_match?: boolean;
}
