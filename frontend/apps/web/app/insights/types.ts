export interface CohortItem {
  applications: number
  sample_size: number
  responses: number
  response_rate: number
  interviews: number
  interview_rate: number
  offers: number
  offer_rate: number
}

export interface ResumeCohort extends CohortItem {
  resume_id: number | null
  name: string
  has_resume: boolean
  first_used: string | null
  last_used: string | null
  avg_days_to_response: number | null
}

export interface PlatformCohort extends CohortItem {
  platform_id: number | null
  name: string
}

export interface SeniorityCohort extends CohortItem {
  seniority: string
}

export interface TechnologyCohort extends CohortItem {
  technology: string
}

export interface StageDuration {
  stage: string
  avg_days: number
  sample_size: number
}

export interface SkillDemand {
  skill: string
  postings: number
  weight: number
}

export interface FilterOptionResume {
  id: number
  name: string
  applications: number
}

export interface FilterOptionPlatform {
  id: number
  name: string
  applications: number
}

export interface FilterOptionSeniority {
  seniority: string
  applications: number
}

export interface FilterOptionTechnology {
  technology: string
  applications: number
}

export interface OverviewSummary {
  total_applications: number
  sample_size: number
  total_saved: number
  responses: number
  response_rate: number
  interviews: number
  interview_rate: number
  offers: number
  offer_rate: number
  rejections: number
  rejection_rate: number
  avg_days_to_response: number | null
}

export interface OverviewFilters {
  resume_id?: number | null
  platform_id?: number | null
  seniority?: string | null
  technology?: string | null
  status?: string | null
}

export interface OverviewResponse {
  summary: OverviewSummary
  by_resume: ResumeCohort[]
  by_platform: PlatformCohort[]
  by_seniority: SeniorityCohort[]
  by_technology: TechnologyCohort[]
  stage_duration: StageDuration[]
  skills_demand: SkillDemand[]
  filters: {
    resumes: FilterOptionResume[]
    resumes_without: number
    platforms: FilterOptionPlatform[]
    seniorities: FilterOptionSeniority[]
    technologies: FilterOptionTechnology[]
    statuses: string[]
  }
  definitions: Record<string, string>
}

export interface MatchDimension {
  key: string
  label: string
  weight: number
  score: number | null
  summary: string
  evidence: (string | { label: string; weight?: number })[]
  gaps: (string | { label: string; weight?: number })[]
  missing: string[]
}

export interface MatchJob {
  id: number
  job_title: string
  company: string | null
  seniority: string
  work_mode: string | null
  contract_type: string | null
  salary: string
  status: string
  current_stage: string
  platform: string | null
  applied_at: string | null
  has_description: boolean
}

export interface MatchReport {
  job: MatchJob
  resume: { id: number | null; name: string | null; used_profile_fallback: boolean }
  overall_score: number | null
  verdict: string
  dimensions: MatchDimension[]
  missing_data: string[]
}

export interface RankedDimension {
  key: string
  label: string
  weight: number
  score: number | null
  summary: string
}

export interface RankedJob extends MatchJob {
  overall_score: number | null
  verdict: string
  dimensions: RankedDimension[]
}

export interface RankingResponse {
  resume: { id: number | null; name: string | null; used_profile_fallback: boolean }
  count: number
  jobs: RankedJob[]
}

export type ApiResult<T> = { data: T; error: null } | { data: null; error: string }
