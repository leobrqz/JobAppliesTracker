import type { components } from "./api.generated"

export type ApplicationCreate = components["schemas"]["ApplicationCreate"]
export type ApplicationUpdate = components["schemas"]["ApplicationUpdate"]
export type ApplicationResponse = components["schemas"]["ApplicationResponse"] & {
  job_description?: string | null
}
export type ApplicationCreateInput = ApplicationCreate & {
  job_description?: string | null
}
export type ApplicationUpdateInput = ApplicationUpdate & {
  job_description?: string | null
}

export type AppointmentCreate = components["schemas"]["AppointmentCreate"]
export type AppointmentUpdate = components["schemas"]["AppointmentUpdate"]
export type AppointmentResponse = components["schemas"]["AppointmentResponse"]

export type CompanyCreate = components["schemas"]["CompanyCreate"]
export type CompanyUpdate = components["schemas"]["CompanyUpdate"]
export type CompanyResponse = components["schemas"]["CompanyResponse"]

export type ApplicationHistoryCreate = components["schemas"]["ApplicationHistoryCreate"]
export type ApplicationHistoryUpdate = components["schemas"]["ApplicationHistoryUpdate"]
export type ApplicationHistoryResponse = components["schemas"]["ApplicationHistoryResponse"]

export type JobPlatformCreate = components["schemas"]["JobPlatformCreate"]
export type JobPlatformUpdate = components["schemas"]["JobPlatformUpdate"]
export type JobPlatformResponse = components["schemas"]["JobPlatformResponse"]

export type PlatformTemplateResponse = components["schemas"]["PlatformTemplateResponse"]

export type ProfileDataCreate = components["schemas"]["ProfileDataCreate"]
export type ProfileDataUpdate = components["schemas"]["ProfileDataUpdate"]
export type ProfileDataResponse = components["schemas"]["ProfileDataResponse"]

export type ExperienceEntryCreate = components["schemas"]["ExperienceEntryCreate"]
export type ExperienceEntryUpdate = components["schemas"]["ExperienceEntryUpdate"]
export type ExperienceEntryResponse = components["schemas"]["ExperienceEntryResponse"]
export type ExperienceBulletCreate = components["schemas"]["ExperienceBulletCreate"]
export type ExperienceBulletUpdate = components["schemas"]["ExperienceBulletUpdate"]
export type ExperienceBulletResponse = components["schemas"]["ExperienceBulletResponse"]
export type ExperienceReorderItem = components["schemas"]["ExperienceReorderItem"]

export type EducationEntryCreate = components["schemas"]["EducationEntryCreate"]
export type EducationEntryUpdate = components["schemas"]["EducationEntryUpdate"]
export type EducationEntryResponse = components["schemas"]["EducationEntryResponse"]
export type EducationHighlightCreate = components["schemas"]["EducationHighlightCreate"]
export type EducationHighlightUpdate = components["schemas"]["EducationHighlightUpdate"]
export type EducationHighlightResponse = components["schemas"]["EducationHighlightResponse"]
export type EducationReorderItem = components["schemas"]["EducationReorderItem"]

export type ProjectEntryCreate = components["schemas"]["ProjectEntryCreate"]
export type ProjectEntryUpdate = components["schemas"]["ProjectEntryUpdate"]
export type ProjectEntryResponse = components["schemas"]["ProjectEntryResponse"]
export type ProjectBulletCreate = components["schemas"]["ProjectBulletCreate"]
export type ProjectBulletUpdate = components["schemas"]["ProjectBulletUpdate"]
export type ProjectBulletResponse = components["schemas"]["ProjectBulletResponse"]
export type ProjectReorderItem = components["schemas"]["ProjectReorderItem"]

export type SkillGroupCreate = components["schemas"]["SkillGroupCreate"]
export type SkillGroupUpdate = components["schemas"]["SkillGroupUpdate"]
export type SkillGroupResponse = components["schemas"]["SkillGroupResponse"]
export type SkillItemCreate = components["schemas"]["SkillItemCreate"]
export type SkillItemUpdate = components["schemas"]["SkillItemUpdate"]
export type SkillItemResponse = components["schemas"]["SkillItemResponse"]
export type SkillReorderItem = components["schemas"]["SkillReorderItem"]

export type CertificationEntryCreate = components["schemas"]["CertificationEntryCreate"]
export type CertificationEntryUpdate = components["schemas"]["CertificationEntryUpdate"]
export type CertificationEntryResponse = components["schemas"]["CertificationEntryResponse"]
export type CertificationReorderItem = components["schemas"]["CertificationReorderItem"]

export type CourseEntryCreate = components["schemas"]["CourseEntryCreate"]
export type CourseEntryUpdate = components["schemas"]["CourseEntryUpdate"]
export type CourseEntryResponse = components["schemas"]["CourseEntryResponse"]
export type CourseReorderItem = components["schemas"]["CourseReorderItem"]

export type ProfileAboutMeUpdate = components["schemas"]["ProfileAboutMeUpdate"]
export type ProfileAboutMeResponse = components["schemas"]["ProfileAboutMeResponse"]

export type ResumeUpdate = components["schemas"]["ResumeUpdate"]
export type ResumeResponse = components["schemas"]["ResumeResponse"]

export type DashboardSummary = components["schemas"]["DashboardSummary"] & {
  total_saved?: number
  conversion_rate?: number
  total_no_response?: number
  avg_days_to_response?: number | null
}
export type StageAvg = components["schemas"]["StageAvg"]
export type StatusDistributionItem = components["schemas"]["StatusDistributionItem"]
export type RecentApplicationItem = components["schemas"]["RecentApplicationItem"]
export type PlatformRankingItem = components["schemas"]["PlatformRankingItem"]
export type HeatmapItem = components["schemas"]["HeatmapItem"]

export interface ApplicationFilters {
  status?: string
  stage?: string
  platform_id?: number
  company_id?: number
  work_mode?: string
  q?: string
  archived?: boolean
}

export interface StageResponse {
  id: number
  name: string
  position: number
  count: number
}

export type ActionStatus = "open" | "done" | "cancelled"
export type ActionPriority = "low" | "medium" | "high"

export interface ChecklistItemResponse {
  id: number
  action_id: number
  label: string
  done: boolean
  position: number
  created_at: string
  updated_at: string
}

export interface ActionResponse {
  id: number
  application_id: number
  contact_id: number | null
  title: string
  description: string | null
  status: ActionStatus
  priority: ActionPriority
  due_at: string | null
  remind_at: string | null
  completed_at: string | null
  checklist: ChecklistItemResponse[]
  created_at: string
  updated_at: string
}

export interface ActionCreate {
  application_id: number
  title: string
  description?: string | null
  status?: ActionStatus
  priority?: ActionPriority
  due_at?: string | null
  remind_at?: string | null
  contact_id?: number | null
  checklist?: string[]
}

export interface ActionUpdate {
  title?: string
  description?: string | null
  status?: ActionStatus
  priority?: ActionPriority
  due_at?: string | null
  remind_at?: string | null
  contact_id?: number | null
}

export interface ContactResponse {
  id: number
  application_id: number
  name: string
  role: string | null
  email: string | null
  phone: string | null
  linkedin_url: string | null
  notes: string | null
  created_at: string
  updated_at: string
}

export interface ContactCreate {
  application_id: number
  name: string
  role?: string | null
  email?: string | null
  phone?: string | null
  linkedin_url?: string | null
  notes?: string | null
}

export type ContactUpdate = Partial<Omit<ContactCreate, "application_id">>

export interface DuplicateMatch {
  application_id: number
  job_title: string
  company: string | null
  status: string
  archived: boolean
  application_url: string | null
  match_type: "url" | "company_role"
}

export interface CapturedJobFields {
  job_title: string | null
  company: string | null
  location: string | null
  work_mode: string | null
  contract_type: string | null
  seniority: string | null
  salary: string | null
  salary_currency: string | null
  pay_period: string | null
  platform_id: number | null
  platform_name: string | null
  status: string
  current_stage: string
}

export interface JobCaptureRequest {
  url: string
  company?: string
  job_title?: string
  exclude_application_id?: number
}

export interface JobCapturePreview {
  url: string
  final_url: string
  source: string
  fields: CapturedJobFields
  description: string | null
  warnings: string[]
  duplicates: DuplicateMatch[]
}

export type DocumentType = "resume" | "cover_letter" | "portfolio" | "other"

export interface ApplicationDocumentResponse {
  id: number
  application_id: number
  name: string
  document_type: DocumentType
  file_name: string | null
  content_type: string | null
  size_bytes: number
  description: string | null
  created_at: string
  updated_at: string
}
