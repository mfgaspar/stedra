export const MAX_ATTACHMENT_FILES = 10
export const MAX_ATTACHMENT_FILE_BYTES = 10 * 1024 * 1024
export const MAX_ATTACHMENT_TOTAL_BYTES = 25 * 1024 * 1024

// Keep in sync with src/stedra/repos/files.py:DOCUMENT_EXTENSIONS.
export const ACCEPTED_ATTACHMENT_EXTENSIONS = [
  '.md',
  '.markdown',
  '.txt',
  '.rst',
  '.adoc',
  '.pdf',
  '.docx',
  '.csv',
  '.json',
  '.yaml',
  '.yml',
  '.png',
  '.jpg',
  '.jpeg',
  '.gif',
  '.svg',
  '.webp',
] as const

export interface AttachmentIssue {
  file: File
  message: string
}

export interface AttachmentAssessment {
  supportedFiles: File[]
  issues: AttachmentIssue[]
  totalBytes: number
  canUpload: boolean
}

export function assessAttachments(files: readonly File[]): AttachmentAssessment {
  const issues: AttachmentIssue[] = []
  const supportedFiles: File[] = []
  const totalBytes = files.reduce((total, file) => total + file.size, 0)
  let cumulativeBytes = 0

  files.forEach((file, index) => {
    const extensionIsSupported = ACCEPTED_ATTACHMENT_EXTENSIONS.some((extension) =>
      file.name.toLowerCase().endsWith(extension),
    )
    let supported = extensionIsSupported

    if (!extensionIsSupported) issues.push({ file, message: 'Unsupported file type.' })
    if (file.size > MAX_ATTACHMENT_FILE_BYTES) {
      supported = false
      issues.push({ file, message: 'File is larger than 10 MiB.' })
    }
    if (index >= MAX_ATTACHMENT_FILES) {
      issues.push({ file, message: 'Only the first 10 files can be uploaded.' })
    }
    if (supported) supportedFiles.push(file)

    cumulativeBytes += file.size
    if (cumulativeBytes > MAX_ATTACHMENT_TOTAL_BYTES) {
      issues.push({ file, message: 'Remove this file to stay within the 25 MiB total limit.' })
    }
  })

  return {
    supportedFiles,
    issues,
    totalBytes,
    canUpload: files.length > 0 && issues.length === 0,
  }
}

export function formatAttachmentBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KiB`
  return `${(Math.ceil((bytes / (1024 * 1024)) * 10) / 10).toFixed(1)} MiB`
}

export function attachmentDisplayName(file: File): string {
  return file.webkitRelativePath || file.name
}
