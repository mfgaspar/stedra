/** A failed request: the HTTP status and the server's `detail`, rendered readable. */
export class ApiError extends Error {
  readonly status: number
  readonly detail: string
  /** The parsed error body, for callers that need more than the detail string. */
  readonly body: unknown

  constructor(status: number, detail: string, body?: unknown) {
    super(detail)
    this.name = 'ApiError'
    this.status = status
    this.detail = detail
    this.body = body
  }
}

/** Status 0: the server couldn't be reached at all (network, CORS, DNS). */
export const NETWORK_ERROR = 0

interface ValidationIssue {
  loc?: (string | number)[]
  msg?: string
  type?: string
}

/**
 * `detail` is a string for Stedra's own errors and an array of issues for FastAPI's 422
 * validation errors: render either as one readable line.
 */
export function renderDetail(detail: unknown, fallback = 'Request failed'): string {
  if (typeof detail === 'string') return detail || fallback
  if (Array.isArray(detail)) {
    const lines = detail.map((issue: ValidationIssue | string) => {
      if (typeof issue === 'string') return issue
      const loc = (issue.loc ?? []).filter((part) => part !== 'body' && part !== 'query' && part !== 'path')
      const where = loc.length ? `${loc.join('.')}: ` : ''
      return `${where}${issue.msg ?? 'invalid'}`
    })
    return lines.join('; ') || fallback
  }
  if (detail && typeof detail === 'object') return JSON.stringify(detail)
  return fallback
}

/** Readable message for anything thrown by a request. */
export function errorMessage(error: unknown): string {
  if (error instanceof ApiError) return error.detail
  if (error instanceof Error) return error.message
  return String(error)
}

export type QueryValue = string | number | boolean | null | undefined
export type Query = Record<string, QueryValue | QueryValue[]>

export interface RequestOptions {
  query?: Query
  body?: unknown
  signal?: AbortSignal
  headers?: Record<string, string>
}

export interface Download {
  text: string
  headers: Headers
}

export interface ApiClientOptions {
  baseUrl: string
  /** The bearer to send, or null for none (auth off, or signed out). */
  getToken?: () => string | null | Promise<string | null>
  /**
   * Called once when a request comes back 401: refresh the sign-in and say whether to retry.
   * A false (or a second 401) gives up and the ApiError reaches the caller.
   */
  onUnauthorized?: () => Promise<boolean>
  fetch?: typeof fetch
}

/** Turn a query object into `?a=1&b=2`, leaving out undefined, null and empty strings. */
export function queryString(query?: Query): string {
  if (!query) return ''
  const params = new URLSearchParams()
  for (const [key, value] of Object.entries(query)) {
    const values = Array.isArray(value) ? value : [value]
    for (const v of values) {
      if (v === undefined || v === null || v === '') continue
      params.append(key, String(v))
    }
  }
  const s = params.toString()
  return s ? `?${s}` : ''
}

/** One server connection: JSON in and out, bearer from the session, one retry after a 401. */
export class ApiClient {
  readonly baseUrl: string
  private readonly opts: ApiClientOptions

  constructor(opts: ApiClientOptions) {
    this.baseUrl = opts.baseUrl.replace(/\/+$/, '')
    this.opts = opts
  }

  url(path: string, query?: Query): string {
    return `${this.baseUrl}${path.startsWith('/') ? path : `/${path}`}${queryString(query)}`
  }

  /** The raw fetch with auth headers and the 401 retry; throws ApiError for non-2xx. */
  async fetchRaw(method: string, path: string, options: RequestOptions = {}): Promise<Response> {
    const attempt = async () => {
      const headers: Record<string, string> = { Accept: 'application/json', ...options.headers }
      const token = await this.opts.getToken?.()
      if (token) headers.Authorization = `Bearer ${token}`
      let body: BodyInit | undefined
      if (options.body instanceof FormData) {
        body = options.body // the browser sets the multipart boundary
      } else if (options.body !== undefined) {
        headers['Content-Type'] = 'application/json'
        body = JSON.stringify(options.body)
      }
      const doFetch = this.opts.fetch ?? fetch
      try {
        return await doFetch(this.url(path, options.query), { method, headers, body, signal: options.signal })
      } catch (err) {
        if (options.signal?.aborted) throw err
        throw new ApiError(NETWORK_ERROR, `Can't reach ${this.baseUrl}`, err)
      }
    }

    let res = await attempt()
    if (res.status === 401 && this.opts.onUnauthorized) {
      const retry = await this.opts.onUnauthorized()
      if (retry) res = await attempt()
    }
    if (!res.ok) throw await toApiError(res)
    return res
  }

  async request<T>(method: string, path: string, options: RequestOptions = {}): Promise<T> {
    const res = await this.fetchRaw(method, path, options)
    if (res.status === 204) return undefined as T
    const text = await res.text()
    if (!text) return undefined as T
    const type = res.headers.get('content-type') ?? ''
    return (type.includes('json') ? JSON.parse(text) : text) as T
  }

  get<T>(path: string, query?: Query, signal?: AbortSignal) {
    return this.request<T>('GET', path, { query, signal })
  }
  post<T>(path: string, body?: unknown, query?: Query) {
    return this.request<T>('POST', path, { body: body ?? {}, query })
  }
  /** A multipart upload (files). */
  postForm<T>(path: string, form: FormData) {
    return this.request<T>('POST', path, { body: form })
  }
  put<T>(path: string, body?: unknown) {
    return this.request<T>('PUT', path, { body: body ?? {} })
  }
  patch<T>(path: string, body?: unknown) {
    return this.request<T>('PATCH', path, { body: body ?? {} })
  }
  delete<T>(path: string, query?: Query) {
    return this.request<T>('DELETE', path, { query })
  }

  /** A text download (the audit CSV) with its headers, for cursors like X-Next-Before. */
  async download(path: string, query?: Query, signal?: AbortSignal): Promise<Download> {
    const res = await this.fetchRaw('GET', path, { query, signal, headers: { Accept: 'text/csv, */*' } })
    return { text: await res.text(), headers: res.headers }
  }
}

async function toApiError(res: Response): Promise<ApiError> {
  let body: unknown = undefined
  let text = ''
  try {
    text = await res.text()
    body = text ? JSON.parse(text) : undefined
  } catch {
    body = text
  }
  const fallback = `${res.status} ${res.statusText || 'error'}`.trim()
  if (body && typeof body === 'object' && 'detail' in body) {
    const b = body as { detail: unknown }
    return new ApiError(res.status, renderDetail(b.detail, fallback), body)
  }
  return new ApiError(res.status, typeof body === 'string' && body ? body : fallback, body)
}
