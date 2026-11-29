import { defineStore } from 'pinia'
import { computed, ref } from 'vue'

import { FALLBACK_FORMATS } from '@/constants/capture'
import { eventSocket } from '@/services/eventSocket'
import { projectService } from '@/services/projectService'
import type { OutputFormat, Project, ProjectCreate, ProjectUpdate, Subject } from '@/types'

export const useProjectStore = defineStore('projects', () => {
  const projects = ref<Project[]>([])
  const formats = ref<OutputFormat[]>(FALLBACK_FORMATS)
  const activeProjectId = ref<number | null>(null)
  const activeClassId = ref<number | null>(null)
  // Subject projects: the individual being photographed, and the subjects of the active class.
  const activeSubjectId = ref<number | null>(null)
  const subjects = ref<Subject[]>([])
  const loaded = ref(false)
  const loadError = ref<string | null>(null)

  const activeProject = computed(() => projects.value.find((p) => p.id === activeProjectId.value) ?? null)
  const activeClass = computed(
    () => activeProject.value?.classes.find((c) => c.id === activeClassId.value) ?? null,
  )
  const tracksSubjects = computed(() => activeProject.value?.subject_mode ?? false)
  const activeSubject = computed(() => subjects.value.find((s) => s.id === activeSubjectId.value) ?? null)

  let started = false

  async function init() {
    if (started) return
    started = true
    eventSocket.on('project.updated', ({ id }: { id: number }) => void refreshProject(id))
    eventSocket.on('project.deleted', ({ id }: { id: number }) => dropProject(id))
    eventSocket.on('capture.completed', () => activeProjectId.value && void refreshProject(activeProjectId.value))
    eventSocket.on('capture.deleted', ({ project_id }: { project_id: number }) => void refreshProject(project_id))
    eventSocket.on('capture.completed', () => void loadSubjects())
    eventSocket.on('subjects.updated', ({ class_id }: { class_id: number }) => {
      if (class_id === activeClassId.value) void loadSubjects()
    })
    await load()
  }

  async function load() {
    try {
      const [list, fmts, session] = await Promise.all([
        projectService.list(),
        projectService.formats(),
        projectService.session(),
      ])
      projects.value = list
      formats.value = fmts
      activeProjectId.value = list.some((p) => p.id === session.active_project_id) ? session.active_project_id : null
      activeClassId.value = activeProjectId.value ? session.active_class_id : null
      activeSubjectId.value = activeProjectId.value ? session.active_subject_id : null
      await loadSubjects()
      loadError.value = null
    } catch (err) {
      loadError.value = err instanceof Error ? err.message : String(err)
    } finally {
      loaded.value = true
    }
  }

  function upsert(project: Project) {
    const i = projects.value.findIndex((p) => p.id === project.id)
    if (i === -1) projects.value.unshift(project)
    else projects.value.splice(i, 1, project)
    if (project.id === activeProjectId.value && !project.classes.some((c) => c.id === activeClassId.value)) {
      activeClassId.value = project.classes[0]?.id ?? null
    }
  }

  function dropProject(id: number) {
    projects.value = projects.value.filter((p) => p.id !== id)
    if (activeProjectId.value === id) {
      activeProjectId.value = null
      activeClassId.value = null
    }
  }

  async function refreshProject(id: number) {
    try {
      upsert(await projectService.get(id))
    } catch {
      dropProject(id)
    }
  }

  async function persistSession() {
    // The backend keeps the subject only if it belongs to the class; otherwise it
    // resumes the subject last used in that class (or none).
    const saved = await projectService.saveSession({
      active_project_id: activeProjectId.value,
      active_class_id: activeClassId.value,
      active_subject_id: activeSubjectId.value,
    })
    activeClassId.value = saved.active_class_id
    activeSubjectId.value = saved.active_subject_id
    await loadSubjects()
  }

  async function loadSubjects() {
    const project = activeProject.value
    const classId = activeClassId.value
    if (!project?.subject_mode || !classId) {
      subjects.value = []
      return
    }
    try {
      const list = await projectService.subjects(project.id, classId)
      if (classId === activeClassId.value) subjects.value = list
    } catch {
      subjects.value = []
    }
  }

  async function selectProject(id: number | null) {
    activeProjectId.value = id
    activeClassId.value = null
    activeSubjectId.value = null
    await persistSession()
  }

  async function selectClass(id: number) {
    activeClassId.value = id
    await persistSession()
  }

  async function selectSubject(id: number) {
    activeSubjectId.value = id
    await persistSession()
  }

  /** Name the subject to photograph next: an existing name in the class is selected again. */
  async function nameSubject(name: string) {
    const project = activeProject.value
    const classId = activeClassId.value
    if (!project || !classId) return null
    const subject = await projectService.nameSubject(project.id, classId, name)
    activeSubjectId.value = subject.id
    await persistSession()
    return subject
  }

  async function renameSubject(subjectId: number, name: string) {
    const project = activeProject.value
    if (!project || !activeClassId.value) return
    await projectService.renameSubject(project.id, activeClassId.value, subjectId, name)
    await loadSubjects()
  }

  async function removeSubject(subjectId: number) {
    const project = activeProject.value
    if (!project || !activeClassId.value) return
    await projectService.removeSubject(project.id, activeClassId.value, subjectId)
    if (activeSubjectId.value === subjectId) activeSubjectId.value = null
    await persistSession()
  }

  function stepClass(delta: 1 | -1) {
    const classes = activeProject.value?.classes ?? []
    if (!classes.length) return
    const i = classes.findIndex((c) => c.id === activeClassId.value)
    const next = classes[(i + delta + classes.length) % classes.length]!
    void selectClass(next.id)
  }

  async function create(data: ProjectCreate) {
    const project = await projectService.create(data)
    upsert(project)
    await selectProject(project.id)
    return project
  }

  async function update(id: number, data: ProjectUpdate) {
    const project = await projectService.update(id, data)
    upsert(project)
    return project
  }

  async function remove(id: number, deleteFiles = false) {
    const result = await projectService.remove(id, deleteFiles)
    dropProject(id)
    return result
  }

  async function addClass(id: number, name: string) {
    upsert(await projectService.addClass(id, name))
  }

  async function renameClass(id: number, classId: number, name: string) {
    upsert(await projectService.renameClass(id, classId, name))
  }

  async function removeClass(id: number, classId: number) {
    upsert(await projectService.removeClass(id, classId))
  }

  async function moveClass(id: number, classId: number, delta: 1 | -1) {
    const project = projects.value.find((p) => p.id === id)
    if (!project) return
    const ids = project.classes.map((c) => c.id)
    const i = ids.indexOf(classId)
    const j = i + delta
    if (i < 0 || j < 0 || j >= ids.length) return
    ;[ids[i], ids[j]] = [ids[j]!, ids[i]!]
    upsert(await projectService.reorderClasses(id, ids))
  }

  return {
    projects, formats, activeProjectId, activeClassId, activeSubjectId, subjects, loaded, loadError,
    activeProject, activeClass, activeSubject, tracksSubjects,
    init, load, refreshProject, selectProject, selectClass, stepClass,
    loadSubjects, selectSubject, nameSubject, renameSubject, removeSubject,
    create, update, remove, addClass, renameClass, removeClass, moveClass,
  }
})
