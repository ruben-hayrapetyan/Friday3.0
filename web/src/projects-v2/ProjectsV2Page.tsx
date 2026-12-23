// The Projects & exams page (0.5.0; tried beside the old one at /projects-v2 until then): shelves and timelines. Three shelves:
// everything with a deadline on six weeks across (projects and exams, soonest first; assignments stay on To-do), ongoing projects
// with hours a week, and what's finished.
// A project (?id=), an exam (?exam=) or an ongoing project (?ongoing=) opens in a popup in the middle of the screen,
// the shelves dimmed behind it (17 Nov: "i think everything should be a center popup rather than a sidebar or its own
// page"). Addresses keep links and Back working: closing it takes the address off.

import { useQueryClient } from "@tanstack/react-query"
import { useState } from "react"
import { useSearchParams } from "react-router"
import { Icon } from "@/components/fr/controls"
import { Unread } from "@/components/fr/Unread"
import { useExams, useHorizon, useProjects } from "@/hooks/queries"
import { useCommand } from "@/hooks/useCommand"
import { useClock } from "@/hooks/useClock"
import { fromMin } from "@/lib/time"
import { dockRoom } from "@/now/dockRoom"
import { NewExam } from "@/projects/NewExam"
import { NewProject } from "@/projects/NewProject"
import { ProjectDetail } from "@/projects/ProjectDetail"
import { useShell } from "@/shell/ShellContext"
import { Deadlines } from "./Deadlines"
import { ExamPanel } from "./ExamPanel"
import { Finished } from "./Finished"
import { deadlineRows, type Project, type Row } from "./model"
import { NewOngoing } from "./NewOngoing"
import { OngoingDetail, OngoingShelf, useOngoing } from "./Ongoing"
import { ProjectDue } from "./ProjectDue"
import { earlyDays, ProjectOptions, useProjectOptions } from "./ProjectOptions"
import { Popup } from "./Rows"

export function ProjectsV2Page() {
  const { today, layout } = useShell()
  const now = fromMin(useClock()) // the server's local time, as the calendar keeps it
  const readProjects = useProjects()
  const readExams = useExams()
  const readOngoing = useOngoing()
  // counted, or said to be none, once they've come (23 Dec, the audit: "0 with a deadline" while they were read)
  const ready = !!readProjects.data && !!readExams.data
  const projects = readProjects.data ?? []
  const exams = readExams.data ?? []
  const blocks = useHorizon().data?.blocks ?? []
  const ongoing = readOngoing.data ?? []
  const early = earlyDays(useProjectOptions().data ?? [])
  const [params, setParams] = useSearchParams()
  const [creating, setCreating] = useState<"project" | "exam" | "ongoing" | null>(null)
  const rows = deadlineRows(projects, exams, blocks, now)
  const project = projects.find((p) => p.item.id === Number(params.get("id"))) ?? null
  const exam = exams.find((e) => e.item.id === Number(params.get("exam"))) ?? null
  const steady = ongoing.find((o) => o.id === Number(params.get("ongoing"))) ?? null
  const back = () => setParams({})
  const open = (r: Row) => setParams(r.kind === "exam" ? { exam: String(r.id) } : { id: String(r.id) })
  const behind = rows.filter((r) => r.status === "late").length
  const note = [ready && `${rows.length} with a deadline`, readOngoing.data && `${ongoing.length} ongoing`, ready && behind && `${behind} behind`].filter(Boolean).join(" · ")
  const icons = layout.tight // a narrow window: the buttons as icons
  return (
    <>
      <div className="fr-page-head">
        <span className="fr-h fr-title">Projects & exams</span>
        <span className="fr-head-note tnum" style={{ color: "var(--color-neutral-400)", whiteSpace: "nowrap", overflow: "hidden", textOverflow: "ellipsis", minWidth: 0 }}>
          {note}
        </span>
        <div style={{ flex: 1 }} />
        <span style={{ display: "flex", gap: "inherit", flex: "none" }}>
          <button className="btn btn-secondary" onClick={() => setCreating("exam")} aria-label="New exam" title="New exam" style={{ whiteSpace: "nowrap" }}>
            <Icon name="exam" />
            {!icons && "New exam"}
          </button>
          <button className="btn btn-secondary" onClick={() => setCreating("ongoing")} aria-label="New ongoing project" title="New ongoing project: hours a week, no deadline" style={{ whiteSpace: "nowrap" }}>
            <Icon name="repeat" />
            {!icons && "New ongoing"}
          </button>
          <button className="btn btn-primary" onClick={() => setCreating("project")} aria-label="New project" title="New project" style={{ whiteSpace: "nowrap" }}>
            <Icon name="plus" />
            {!icons && "New project"}
          </button>
        </span>
      </div>
      <div className="fr-panel" style={{ position: "relative", overflow: "hidden", display: "flex", flexDirection: "column" }}>
        <div style={{ overflowY: "auto", overflowX: "hidden", minHeight: 0, flex: 1 }}>
          <div className="fr-gutter" style={{ maxWidth: 1180, padding: `28px 40px ${dockRoom(120)}`, display: "flex", flexDirection: "column", gap: 36, minWidth: 0 }}>
            {!readProjects.data && readProjects.isError && <Unread of="your projects" error={readProjects.error} />}
            {!readExams.data && readExams.isError && <Unread of="your exams" error={readExams.error} />}
            {!readOngoing.data && readOngoing.isError && <Unread of="your ongoing projects" error={readOngoing.error} />}
            <Deadlines rows={rows} ready={ready} today={today} opened={project ? { kind: "project", id: project.item.id } : exam ? { kind: "exam", id: exam.item.id } : null} early={early} onOpen={open} />
            <OngoingShelf ongoing={ongoing} ready={!!readOngoing.data} today={today} opened={steady?.id ?? null} onOpen={(id) => setParams({ ongoing: String(id) })} />
            <Finished today={today} asked={!project && params.get("id") ? Number(params.get("id")) : null} />
          </div>
        </div>
      </div>
      {/* one popup over the shelves: another project picked in it swaps what it shows, the popup staying put */}
      {project ? (
        <Popup label={project.item.title} onClose={back} size="project">
          <ProjectDetail
            key={project.item.id}
            p={project}
            all={projects}
            onPick={(id) => setParams({ id: String(id) })}
            top={<ProjectDue key={`d${project.item.id}`} p={project} />}
            after={
              <>
                <ProjectOptions key={`o${project.item.id}`} p={project} />
                <ArchiveBar p={project} onArchived={back} />
              </>
            }
          />
        </Popup>
      ) : exam ? (
        <Popup label={exam.item.title} onClose={back}>
          <ExamPanel key={`e${exam.item.id}`} exam={exam} onDeleted={back} />
        </Popup>
      ) : (
        steady && (
          <Popup label={steady.title} onClose={back}>
            <OngoingDetail key={`o${steady.id}`} o={steady} today={today} onDeleted={back} />
          </Popup>
        )
      )}
      {creating === "project" && <NewProject onClose={(id) => (setCreating(null), id && setParams({ id: String(id) }))} />}
      {creating === "exam" && <NewExam onClose={() => setCreating(null)} />}
      {creating === "ongoing" && <NewOngoing onClose={(id) => (setCreating(null), id && setParams({ ongoing: String(id) }))} />}
    </>
  )
}

/** Archive, in a project's popup: it's done, its open steps put away, and it moves to Finished (Undo, or Open again
 * there, brings it back). */
function ArchiveBar({ p, onArchived }: { p: Project; onArchived: () => void }) {
  const client = useQueryClient()
  const archive = useCommand("project_archive", {
    label: (o) => `${o.result.message}; it's under Finished`,
    optimistic: (c, input) => c.setQueryData<Project[]>(["projects"], (list) => list?.filter((x) => x.item.id !== input.id)),
  })
  // deleted from here too, not only once archived (6 Dec: the user couldn't delete an exam, "make sure this isn't an
  // issue for other types of things"): it and its steps go, and Undo brings them back
  const remove = useCommand("project_delete", {
    label: (o) => o.result.message ?? `${p.item.title} deleted`,
    optimistic: (c, input) => c.setQueryData<Project[]>(["projects"], (list) => list?.filter((x) => x.item.id !== input.id)),
  })
  return (
    <span style={{ display: "flex", justifyContent: "space-between", gap: 12, flexWrap: "wrap" }}>
      <button
        className="btn btn-ghost"
        onClick={() => (onArchived(), archive({ id: p.item.id }).then(() => client.invalidateQueries({ queryKey: ["projects_finished"] })))}
        title="Done with it: its open steps are put away and it moves to Finished"
        style={{ fontSize: 12.5 }}
      >
        <Icon name="archive" size={13} /> Archive
      </button>
      <button
        className="btn btn-ghost"
        onClick={() => (onArchived(), remove({ id: p.item.id }))}
        title="Delete it and its steps (Undo brings them back)"
        style={{ fontSize: 12.5, color: "var(--color-neutral-300)" }}
      >
        <Icon name="trash" size={13} /> Delete project
      </button>
    </span>
  )
}
