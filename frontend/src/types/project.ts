export type FormatKey = 'jpg' | 'png' | 'tiff' | 'png16' | 'npy'

export interface OutputFormat {
  key: FormatKey
  label: string
  kind: 'rgb' | 'depth'
  folder: string
  ext: string
  description: string
}

export interface ProjectClass {
  id: number
  name: string
  position: number
  count: number
  subject_count: number
}

/** One named individual photographed under a class (a child, a cat, one product). */
export interface Subject {
  id: number
  class_id: number
  name: string
  count: number
  created_at: string
  last_used_at: string
}

export interface Project {
  id: number
  name: string
  destination_dir: string
  formats: FormatKey[]
  subject_mode: boolean
  classes: ProjectClass[]
  total_captures: number
  created_at: string
  updated_at: string
}

export interface ProjectCreate {
  name: string
  destination_dir: string
  formats: FormatKey[]
  classes: string[]
  subject_mode: boolean
}

export interface ProjectUpdate {
  name?: string
  destination_dir?: string
  formats?: FormatKey[]
  subject_mode?: boolean
}

export interface ProjectDeleteResult {
  deleted_captures: number
  deleted_files: number
  deleted_folders: number
  errors: string[]
}

export interface SessionState {
  active_project_id: number | null
  active_class_id: number | null
  active_subject_id: number | null
}
