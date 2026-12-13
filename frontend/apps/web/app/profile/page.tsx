"use client"

import { useState } from "react"
import {
  BriefcaseBusiness,
  GraduationCap,
  LayoutGrid,
  FolderGit2,
  Shapes,
  Pencil,
  UserRound,
  X,
} from "lucide-react"
import { Button } from "@workspace/ui/components/button"
import { useProfileData } from "@/hooks/useProfileData"
import { usePreference } from "@/hooks/usePreference"
import { ProfileEditor, fields } from "./ProfileEditor"
import { ProfileDataSection } from "./ProfileDataSection"
import { ResumesSection } from "./ResumesSection"
import { EducationSection } from "./EducationSection"
import { ExperienceSection } from "./ExperienceSection"
import { ProjectsSection } from "./ProjectsSection"
import { SkillsSection } from "./SkillsSection"
import { CertificationsSection } from "./CertificationsSection"
import { CoursesSection } from "./CoursesSection"
import { AboutMeSection } from "./AboutMeSection"
import "./profile.css"

const sections = [
  ["Overview", LayoutGrid],
  ["Experience", BriefcaseBusiness],
  ["Projects", FolderGit2],
  ["Skills", Shapes],
  ["Education", GraduationCap],
] as const

export default function ProfilePage() {
  const profile = useProfileData()
  const entries = new Map(profile.data.map((entry) => [entry.label, entry]))
  const [section, setSection] = useState("Overview")
  const [editing, setEditing] = useState("")
  const name = entries.get("Full Name")?.value
  const [showProgress, setShowProgress] = usePreference(
    "profile.showProgress",
    true
  )
  const completed = fields.filter(({ label }) =>
    entries.get(label)?.value.trim()
  ).length
  const incomplete = completed < fields.length
  const email = entries.get("Email")?.value
  return (
    <>
      <div className="profile-cover">
        <div className="portrait" aria-hidden>
          {name ? (
            name
              .split(/\s+/)
              .slice(0, 2)
              .map((word) => word[0])
              .join("")
              .toUpperCase()
          ) : (
            <UserRound />
          )}
        </div>
        <div className="min-w-0">
          <h1>{name || "My profile"}</h1>
          {!profile.error &&
            !profile.isLoading &&
            (showProgress && incomplete ? (
              <div className="completion">
                <progress
                  aria-label="Profile details"
                  value={completed}
                  max={fields.length}
                />
                <span>
                  {completed} of {fields.length} details added
                </span>
                <button
                  type="button"
                  aria-label="Hide profile progress"
                  title="Hide profile progress"
                  onClick={() => setShowProgress(false)}
                >
                  <X aria-hidden size={14} />
                </button>
              </div>
            ) : (
              email && <p className="profile-email">{email}</p>
            ))}
        </div>
        <Button
          onClick={() => setEditing("Full Name")}
          disabled={!!profile.error || profile.isLoading}
        >
          <Pencil />
          Edit profile
        </Button>
      </div>
      <nav className="profile-tabs" aria-label="Profile sections">
        {sections.map(([label, Icon]) => (
          <button
            key={label}
            aria-pressed={section === label}
            onClick={() => setSection(label)}
          >
            <Icon />
            {label}
          </button>
        ))}
      </nav>
      <div className="profile-panel" key={section}>
        {section === "Overview" && (
          <div className="profile-grid">
            <ProfileDataSection profile={profile} onEdit={setEditing} />
            <div className="flex min-w-0 flex-col gap-5">
              <ResumesSection />
              <AboutMeSection />
            </div>
          </div>
        )}
        {section === "Experience" && <ExperienceSection />}
        {section === "Projects" && <ProjectsSection />}
        {section === "Skills" && <SkillsSection />}
        {section === "Education" && (
          <>
            <EducationSection />
            <CertificationsSection />
            <CoursesSection />
          </>
        )}
      </div>
      {editing && (
        <ProfileEditor
          entries={entries}
          focus={editing}
          close={() => setEditing("")}
          refresh={profile.refetch}
        />
      )}
    </>
  )
}
