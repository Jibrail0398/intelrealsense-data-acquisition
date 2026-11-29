// Same rules as backend app/utils/naming.py, so mistakes show before the request.
const ILLEGAL = /[\\/:*?"<>|\x00-\x1f]/

/** Class and subject names become folder and file names, so they share one rule set. */
export function classNameProblem(raw: string, existing: string[] = [], what = 'Class name'): string | null {
  const name = raw.trim().replace(/\s+/g, ' ')
  if (!name) return `${what} cannot be empty`
  if (ILLEGAL.test(name)) return `${what} cannot contain \\ / : * ? " < > |`
  if (name.startsWith('.')) return `${what} cannot start with a dot`
  if (name.length > 120) return `${what} is too long (max 120 characters)`
  if (existing.some((e) => e.toLowerCase() === name.toLowerCase())) return `"${name}" is already in the list`
  return null
}
