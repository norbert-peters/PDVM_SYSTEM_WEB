import axios from 'axios'

const API_BASE_URL = (import.meta.env.VITE_API_BASE_URL || '/api').replace(/\/+$/, '')

export interface LoginCredentials {
  username: string
  password: string
}

export interface LoginResponse {
  access_token: string
  token_type: string
  user_id: string
  email: string
  name?: string
  password_change_required?: boolean
  auto_select_mandant?: string | null
  user_data?: Record<string, any>
  mandanten?: Array<Record<string, any>>
}

export interface PasswordChangeRequest {
  new_password: string
  confirm_password: string
}

export interface PasswordChangeResponse {
  success: boolean
  message: string
  /** Bei eingeschraenktem Login-Token (maschinelles Passwort): vollwertiges Token nach dem Wechsel */
  access_token?: string
}

export interface KeepAliveResponse {
  ok: boolean
  access_token?: string | null
  idle_timeout?: number | null
  idle_warning?: number | null
  idle_remaining?: number | null
  last_activity?: number | null
}

export interface PdvmRecord {
  uid: string
  name: string
  daten: { [key: string]: any }
  modified_at?: string
}

export interface GcsStichtagResponse {
  stichtag: number
  iso: string | null
  display: string
}

export interface GcsValueResponse {
  gruppe: string
  feld: string
  value: any
}

export interface ViewDefinitionResponse {
  uid: string
  name: string
  daten: Record<string, any>
  root: Record<string, any>
}

export interface ViewBaseRow {
  uid: string
  name: string
  daten: Record<string, any>
  historisch: number
  modified_at?: string | null
}

export interface ViewBaseResponse {
  view_guid: string
  table: string
  rows: ViewBaseRow[]
}

export interface ViewStateResponse {
  view_guid: string
  controls_source: Record<string, any>
  controls_effective: Array<Record<string, any>>
  table_state_source: Record<string, any>
  table_state_effective: Record<string, any>
  meta: Record<string, any>
}

export interface ViewStateUpdateRequest {
  controls_source?: Record<string, any>
  table_state_source?: Record<string, any>
}

export interface ViewMatrixRequest {
  controls_source?: Record<string, any>
  table_state_source?: Record<string, any>
  include_historisch?: boolean
  limit?: number
  offset?: number
}

export interface ViewTableOverrideOptions {
  table?: string | null
  force_table_override?: boolean
}

export type ViewMatrixRow =
  | ({ kind: 'group'; key: string; raw: any; count: number; sum?: number | null })
  | ({ kind: 'data'; group_key?: string } & ViewBaseRow)

export interface ViewMatrixResponse {
  view_guid: string
  table: string
  stichtag: number
  controls_source: Record<string, any>
  controls_effective: Array<Record<string, any>>
  table_state_source: Record<string, any>
  table_state_effective: Record<string, any>
  rows: ViewMatrixRow[]
  totals?: { count: number; sum?: number | null } | null
  dropdowns?: Record<string, any>
  meta: Record<string, any>
}

export interface FrameDefinitionResponse {
  uid: string
  name: string
  daten: Record<string, any>
  root: Record<string, any>
}

export interface DialogDefinitionResponse {
  uid: string
  name: string
  daten: Record<string, any>
  root: Record<string, any>
  root_table: string
  dialog_type?: string | null
  view_guid?: string | null
  edit_type: string
  selection_mode?: 'single' | 'multi' | string
  open_edit_mode?: 'button' | 'double_click' | 'auto' | string
  frame_guid?: string | null
  frame?: FrameDefinitionResponse | null
  tab_modules?: Array<Record<string, any>>
  meta: Record<string, any>
}

export interface DialogRow {
  uid: string
  name: string
}

export interface DialogRowsRequest {
  limit?: number
  offset?: number
  storage_scope?: 'live' | 'draft' | string
  draft_guid?: string | null
}

export interface DialogRowsResponse {
  dialog_guid: string
  table: string
  rows: DialogRow[]
  meta: Record<string, any>
}

export interface DialogRecordResponse {
  uid: string
  name: string
  daten: Record<string, any>
  historisch: number
  modified_at?: string | null
}

export interface DialogRecordUpdateRequest {
  daten: Record<string, any>
  storage_scope?: 'live' | 'draft' | string
  draft_guid?: string | null
}

export interface DialogValidationIssue {
  group: string
  index?: number | null
  field?: string | null
  code: string
  message: string
}

export interface DialogDraftStartRequest {
  name: string
  template_uid?: string | null
  is_template?: boolean | null
  modul_type?: string | null
  create_context?: Record<string, any> | null
}

export interface DialogDraftUpdateRequest {
  daten: Record<string, any>
}

export interface DialogDraftCommitRequest {
  daten?: Record<string, any>
  create_context?: Record<string, any> | null
}

export interface DialogDraftResponse {
  draft_id: string
  name: string
  daten: Record<string, any>
  root_table: string
  edit_type: string
  validation_errors: DialogValidationIssue[]
}

export interface DialogLastCallResponse {
  key: string
  last_call: string | null
}

export interface DialogUiStateResponse {
  group: string
  ui_state: Record<string, any>
}

export interface DialogUiStateUpdateRequest {
  ui_state: Record<string, any>
}

export interface DialogCreateTableOption {
  value: string
  label: string
  scope: string
}

export interface DialogCreateTableOptionsResponse {
  role: string
  tables: DialogCreateTableOption[]
}

export interface WorkflowDraftCreateRequest {
  workflow_type: string
  title: string
  initial_setup?: Record<string, any> | null
  draft_table?: string | null
}

export interface WorkflowDraftItemSaveRequest {
  item_type: string
  item_key: string
  payload: Record<string, any>
}

export interface WorkflowDraftValidationError {
  code: string
  field?: string | null
  message: string
}

export interface WorkflowDraftValidationResponse {
  success: boolean
  message: string
  draft_guid: string
  valid: boolean
  error_count: number
  errors: WorkflowDraftValidationError[]
}

export interface WorkflowDraftLoadResponse {
  success: boolean
  message: string
  draft_guid: string
  name: string
  root: Record<string, any>
  items: Array<{
    item_uid: string
    item_type: string
    item_key: string
    payload: Record<string, any>
    updated_at?: string | null
  }>
}

export interface WorkflowDraftCreateResponse {
  success: boolean
  message: string
  draft_guid: string
  workflow_type: string
  title: string
  status: string
}

export interface WorkflowDraftSaveItemResponse {
  success: boolean
  message: string
  draft_guid: string
  item_uid: string
  item_type: string
  item_key: string
  updated_at: string
}

export interface WorkflowDraftListOpenResponse {
  success: boolean
  message: string
  drafts: Array<{
    draft_guid: string
    title: string
    workflow_type: string
    status: string
    updated_at?: string | null
    revision?: number
  }>
  count: number
}

export interface WorkflowDraftEnsureStepRequest {
  step: number
  table?: string
  module?: string
  head?: string
  draft_table?: string | null
}

export interface WorkflowDraftTableOptions {
  draft_table?: string | null
}

export interface WorkflowDraftEnsureStepResponse {
  success: boolean
  message: string
  draft_guid: string
  step: number
  workflow_name: string
  created_or_present: Record<string, string>
  work_item_uid: string
}

export interface WorkflowDraftCommitLiveRequest {
  draft_table?: string | null
  tables?: string[] | null
  mark_built_if_success?: boolean
  dry_run?: boolean
  persist_report?: boolean
}

export interface WorkflowDraftCommitLiveResponse {
  success: boolean
  message: string
  dry_run: boolean
  draft_guid: string
  workflow_name: string
  workflow_type: string
  created_count: number
  updated_count: number
  skipped_count: number
  error_count: number
  errors: Array<{ table: string; record_uid: string; error: string }>
  details: Array<{ table: string; record_uid: string; status: string; reason?: string }>
  report_saved?: boolean
  report_meta?: {
    report_id?: string
    stored_reports?: number
    saved_at?: string
  }
}

export interface ImportPreviewResponse {
  dataset_uid: string
  table_name: string
  file_format: string
  headers: string[]
  canonical_headers: string[]
  rows: Array<Record<string, any>>
  unmatched_headers: string[]
  preview_mode?: string
}

export interface ImportApplyRequest {
  table_name: string
  dataset_uid: string
  rows: Array<Record<string, any>>
}

export interface ImportApplyResponse {
  updated_count: number
  dataset_uid: string
}

export interface ImportDatasetResponse {
  uid: string
  name: string
  daten: Record<string, any>
}

export interface ImportConfigUpdateRequest {
  table_name: string
  dataset_uid: string
  root_patch?: Record<string, any>
  config_patch?: Record<string, any>
  columns?: string[]
  columns_map?: Record<string, any>
}

export interface ImportClearRequest {
  table_name: string
  dataset_uid: string
}

export interface TableStorageScopeOptions {
  storage_scope?: 'live' | 'draft' | string
  draft_guid?: string | null
}

export interface PasswordResetResponse {
  user_uid: string
  email: string
  email_sent: boolean
  email_error?: string | null
  expires_at: string
}

export interface ForgotPasswordRequest {
  benutzer: string
  email: string
}

export interface DialogTableOverrideOptions {
  dialog_table?: string | null
  storage_scope?: 'live' | 'draft' | string
  draft_guid?: string | null
}

export interface LookupRow {
  uid: string
  name: string
}

export interface LookupResponse {
  table: string
  rows: LookupRow[]
  meta: Record<string, any>
}

export interface MenuRecordResponse {
  uid: string
  name: string
  daten: Record<string, any>
}

export interface MenuRecordUpdateRequest {
  daten: Record<string, any>
}

export interface ControlRecordResponse {
  uid: string
  name: string
  daten: Record<string, any>
  historisch: number
}

export interface ControlListItem {
  uid: string
  name: string
  modul_type?: string | null
  label?: string | null
  type?: string | null
  table?: string | null
  gruppe?: string | null
  field?: string | null
}

export interface ControlListResponse {
  total: number
  skip: number
  limit: number
  items: ControlListItem[]
}

export interface MenuCommandDefinition {
  handler: string
  label?: string
  params?: Array<Record<string, any>>
}

export interface MenuCommandCatalog {
  commands: MenuCommandDefinition[]
  language: string
  default_language: string
}

export interface SystemdatenTextResponse {
  text: string | null
  label: string | null
  name: string | null
}

export interface SystemdatenDropdownResponse {
  map: Record<string, string>
  options: Array<{ key: string; value: string; disabled?: boolean; read_only?: boolean; reason?: string }>
  language: string
  default_language: string
  source?: string
  meta?: Record<string, any>
}

export interface SystemdatenMenuConfigsResponse {
  configs: Record<string, any>
}

// Create axios instance with default config
const api = axios.create({
  baseURL: API_BASE_URL,
})

// Request interceptor to automatically add token to all requests
api.interceptors.request.use(
  (config) => {
    const token = localStorage.getItem('token')
    if (token) {
      config.headers.Authorization = `Bearer ${token}`
    }
    return config
  },
  (error) => Promise.reject(error)
)

// Response interceptor for handling 401 errors globally
api.interceptors.response.use(
  (response) => response,
  (error) => {
    const requestUrl = String(error?.config?.url || '')
    const isAuthEndpoint = requestUrl.includes('/auth/login') || requestUrl.includes('/auth/forgot-password')
    if (error.response?.status === 401 && !isAuthEndpoint) {
      // Unauthorized - Token ungültig oder abgelaufen
      console.log('Token ungültig - automatischer Logout')
      localStorage.removeItem('token')
      localStorage.removeItem('mandant_id')
      // Reload page to trigger login screen
      window.location.href = '/'
    }
    return Promise.reject(error)
  }
)

// Auth API
export const authAPI = {
  login: async (credentials: LoginCredentials): Promise<LoginResponse> => {
    const formData = new FormData()
    formData.append('username', credentials.username)
    formData.append('password', credentials.password)
    
    const response = await api.post('/auth/login', formData)
    return response.data
  },

  changePassword: async (payload: PasswordChangeRequest, token?: string): Promise<PasswordChangeResponse> => {
    const response = await api.post(
      '/auth/password-change',
      payload,
      token
        ? {
            headers: {
              Authorization: `Bearer ${token}`,
            },
          }
        : undefined
    )
    return response.data
  },

  forgotPassword: async (payload: ForgotPasswordRequest): Promise<PasswordResetResponse> => {
    const response = await api.post('/auth/forgot-password', payload)
    return response.data
  },

  keepAlive: async (): Promise<KeepAliveResponse> => {
    const response = await api.post('/auth/keep-alive')
    return response.data
  },
  
  getMe: async (token: string) => {
    const response = await api.get('/auth/me', {
      headers: { Authorization: `Bearer ${token}` }
    })
    return response.data
  },
}

// Oeffentliche Frames (ohne Token): Login-Masken, siehe docs/specs/PDVM_LOGIN_FRAME_SPEC_V1.md
export interface LoginFramesResponse {
  frames: { login: FrameRuntime; forgot: FrameRuntime; change: FrameRuntime }
}

export const publicAPI = {
  getLoginFrames: async (language?: string): Promise<LoginFramesResponse> => {
    // Kurze Zeitgrenze: danach greift der Notfall-Rueckfall im Login (ein Frame-Fehler darf die Anmeldung nicht blockieren)
    const response = await api.get('/public/login-frames', { params: language ? { language } : undefined, timeout: 3000 })
    return response.data
  },
}

// Tables API
export const tablesAPI = {
  getAll: async (tableName: string, token: string): Promise<PdvmRecord[]> => {
    const response = await api.get(`/tables/${tableName}`, {
      headers: { Authorization: `Bearer ${token}` }
    })
    return response.data
  },
  
  getOne: async (tableName: string, uid: string, token: string): Promise<PdvmRecord> => {
    const response = await api.get(`/tables/${tableName}/${uid}`, {
      headers: { Authorization: `Bearer ${token}` }
    })
    return response.data
  },
  
  create: async (tableName: string, data: any, token: string) => {
    const response = await api.post(`/tables/${tableName}`, data, {
      headers: { Authorization: `Bearer ${token}` }
    })
    return response.data
  },
  
  update: async (tableName: string, uid: string, data: any, token: string) => {
    const response = await api.put(`/tables/${tableName}/${uid}`, data, {
      headers: { Authorization: `Bearer ${token}` }
    })
    return response.data
  },
  
  delete: async (tableName: string, uid: string, token: string) => {
    const response = await api.delete(`/tables/${tableName}/${uid}`, {
      headers: { Authorization: `Bearer ${token}` }
    })
    return response.data
  },

  getAllScoped: async (tableName: string, opts?: TableStorageScopeOptions): Promise<any[]> => {
    const response = await api.get(`/tables/${tableName}`, {
      params: {
        ...(opts?.storage_scope ? { storage_scope: opts.storage_scope } : null),
        ...(opts?.draft_guid ? { draft_guid: opts.draft_guid } : null),
      } as any,
    })
    return response.data
  },

  getOneScoped: async (tableName: string, uid: string, opts?: TableStorageScopeOptions): Promise<any> => {
    const response = await api.get(`/tables/${tableName}/${uid}`, {
      params: {
        ...(opts?.storage_scope ? { storage_scope: opts.storage_scope } : null),
        ...(opts?.draft_guid ? { draft_guid: opts.draft_guid } : null),
      } as any,
    })
    return response.data
  },

  createScoped: async (tableName: string, data: any, opts?: TableStorageScopeOptions): Promise<any> => {
    const response = await api.post(`/tables/${tableName}`, data, {
      params: {
        ...(opts?.storage_scope ? { storage_scope: opts.storage_scope } : null),
        ...(opts?.draft_guid ? { draft_guid: opts.draft_guid } : null),
      } as any,
    })
    return response.data
  },

  updateScoped: async (tableName: string, uid: string, data: any, opts?: TableStorageScopeOptions): Promise<any> => {
    const response = await api.put(`/tables/${tableName}/${uid}`, data, {
      params: {
        ...(opts?.storage_scope ? { storage_scope: opts.storage_scope } : null),
        ...(opts?.draft_guid ? { draft_guid: opts.draft_guid } : null),
      } as any,
    })
    return response.data
  },

  deleteScoped: async (tableName: string, uid: string, opts?: TableStorageScopeOptions): Promise<any> => {
    const response = await api.delete(`/tables/${tableName}/${uid}`, {
      params: {
        ...(opts?.storage_scope ? { storage_scope: opts.storage_scope } : null),
        ...(opts?.draft_guid ? { draft_guid: opts.draft_guid } : null),
      } as any,
    })
    return response.data
  },
}

// Menu API
export const menuAPI = {
  getUserStartMenu: async (token: string) => {
    const response = await api.get('/menu/user/start', {
      headers: { Authorization: `Bearer ${token}` }
    })
    return response.data
  },
}

// Mandanten API
export interface MandantCreateResult {
  success: boolean
  mandant_id: string
  name: string
  saved: boolean
  access_granted: boolean
  access_error: string | null
  database: { status: 'created' | 'failed' | 'skipped'; name: string | null; message: string }
}

export const mandantenAPI = {
  getAll: async (token: string) => {
    const response = await api.get('/mandanten', {
      headers: { Authorization: `Bearer ${token}` }
    })
    return response.data
  },
  
  selectMandant: async (mandantId: string) => {
    const response = await api.post(`/mandanten/select`, { mandant_id: mandantId })
    return response.data
  },

  getTemplate: async (): Promise<{ template: Record<string, any>; frame_guid: string }> => {
    const response = await api.get('/mandanten/template')
    return response.data
  },

  /** Legt den Mandanten an (nur Superadmin): Satz, Zuweisung an den Anleger, Datenbank. Teilfehler stehen im Ergebnis. */
  create: async (data: Record<string, any>): Promise<MandantCreateResult> => {
    const response = await api.post('/mandanten/create', data)
    return response.data
  },
}

// Frames API (Runtime-Modell: Frame + aufgeloeste Controls, auch vor der Mandantenwahl)
export interface FrameRuntimeField {
  key: string
  control_uid: string | null
  tab: number
  display_order: number
  type: string
  label: string
  /** Nur Aktionen (`type` = `action`) tragen einen Tooltip; Eingabefelder haben nur die Hilfe (Regel 1.27) */
  tooltip: string | null
  gruppe: string
  feld: string
  source_path: string
  save_path: string | null
  table: string | null
  read_only: boolean
  immutable: boolean
  immutable_after: string | null
  default: any
  configs: Record<string, any>
  options: Array<{ value: string; label: string }>
  resolution_warning: string | null
}

export interface FrameRuntime {
  uid: string
  name: string
  root: { EDIT_TYPE?: string | null; FRAME_TYPE?: string | null; ROOT_TABLE?: string | null; TABLE?: string | null }
  tabs: Array<{ index: number; head: string }>
  fields: FrameRuntimeField[]
}

export const framesAPI = {
  getRuntime: async (frameGuid: string): Promise<FrameRuntime> => {
    const response = await api.get(`/frames/${frameGuid}/runtime`)
    return response.data
  },
}

// Frame-Aktionen (Backend-Register, Regel 2.17)
export interface FrameActionStateEntry {
  allowed: boolean
  reason: string | null
  state: Record<string, any> | null
  /** `host`: Der Dialog fuehrt die Aktion selbst aus (z. B. Workflow-Builder), das Backend liefert nur die Rechte. */
  executor?: 'server' | 'host'
}

export interface FrameActionResult {
  status: 'ok' | 'error'
  message: string
  message_key: string
  severity: 'info' | 'warning' | 'error'
  refresh: Array<'record' | 'rows' | 'state'>
  data: Record<string, any>
}

export const frameActionsAPI = {
  getStates: async (table: string, uid: string | null, ids: string[]): Promise<Record<string, FrameActionStateEntry>> => {
    const response = await api.post('/frame-actions/state', { table, uid: uid || undefined, ids })
    return response.data.states
  },
  run: async (actionId: string, table: string, uid: string, params?: Record<string, string>): Promise<FrameActionResult> => {
    const response = await api.post(`/frame-actions/${encodeURIComponent(actionId)}/run`, { table, uid, params: params || {} })
    return response.data
  },
}

// Credentials API (write-only: das Passwort wird nie zurueckgegeben)
export interface CredentialInfo {
  name: string
  exists: boolean
  source: 'env' | 'store' | null
  user: string | null
  ssl: boolean
  updated_at: string | null
  has_previous?: boolean
  can_change?: boolean
  can_rollback?: boolean
  reason?: string
}

export const credentialsAPI = {
  getInfo: async (name: string): Promise<CredentialInfo> => {
    const response = await api.get(`/credentials/${encodeURIComponent(name)}`)
    return response.data
  },
  setPassword: async (name: string, password: string): Promise<CredentialInfo> => {
    const response = await api.put(`/credentials/${encodeURIComponent(name)}`, { password })
    return response.data
  },
  rollback: async (name: string): Promise<CredentialInfo> => {
    const response = await api.post(`/credentials/${encodeURIComponent(name)}/rollback`)
    return response.data
  },
}

// GCS API
export const gcsAPI = {
  getValue: async (gruppe: string, feld: string): Promise<GcsValueResponse> => {
    const response = await api.get('/gcs/value', {
      params: { gruppe, feld },
    })
    return response.data
  },

  getStichtag: async (): Promise<GcsStichtagResponse> => {
    const response = await api.get('/gcs/stichtag')
    return response.data
  },

  setStichtagIso: async (iso: string): Promise<{ success: boolean } & GcsStichtagResponse> => {
    const response = await api.post('/gcs/stichtag', { iso })
    return response.data
  },
}

// Views API
export const viewsAPI = {
  getDefinition: async (viewGuid: string): Promise<ViewDefinitionResponse> => {
    const response = await api.get(`/views/${viewGuid}`)
    return response.data
  },

  getBase: async (viewGuid: string, limit: number = 200): Promise<ViewBaseResponse> => {
    const response = await api.get(`/views/${viewGuid}/base`, {
      params: { limit },
    })
    return response.data
  },

  getState: async (viewGuid: string, opts?: { table?: string; edit_type?: string; force_table_override?: boolean }): Promise<ViewStateResponse> => {
    const response = await api.get(`/views/${viewGuid}/state`, {
      params: {
        ...(opts?.table ? { table: opts.table } : null),
        ...(opts?.edit_type ? { edit_type: opts.edit_type } : null),
        ...(opts?.force_table_override ? { force_table_override: true } : null),
      } as any,
    })
    return response.data
  },

  putState: async (viewGuid: string, controlsSource: Record<string, any>): Promise<ViewStateResponse> => {
    const response = await api.put(`/views/${viewGuid}/state`, {
      controls_source: controlsSource,
    } satisfies ViewStateUpdateRequest)
    return response.data
  },

  putStateFull: async (
    viewGuid: string,
    payload: ViewStateUpdateRequest,
    opts?: { table?: string; edit_type?: string; force_table_override?: boolean },
  ): Promise<ViewStateResponse> => {
    const response = await api.put(`/views/${viewGuid}/state`, payload, {
      params: {
        ...(opts?.table ? { table: opts.table } : null),
        ...(opts?.edit_type ? { edit_type: opts.edit_type } : null),
        ...(opts?.force_table_override ? { force_table_override: true } : null),
      } as any,
    })
    return response.data
  },

  postMatrix: async (
    viewGuid: string,
    payload: ViewMatrixRequest,
    opts?: ViewTableOverrideOptions & { edit_type?: string },
  ): Promise<ViewMatrixResponse> => {
    const response = await api.post(`/views/${viewGuid}/matrix`, payload, {
      params: {
        ...(opts?.table ? { table: opts.table } : null),
        ...(opts?.edit_type ? { edit_type: opts.edit_type } : null),
        ...(opts?.force_table_override ? { force_table_override: true } : null),
      } as any,
    })
    return response.data
  },
}

// Dialogs API
export const dialogsAPI = {
  getFrameDefinition: async (frameGuid: string): Promise<FrameDefinitionResponse> => {
    const response = await api.get(`/dialogs/frame/${frameGuid}`)
    return response.data
  },

  getDefinition: async (dialogGuid: string, opts?: DialogTableOverrideOptions): Promise<DialogDefinitionResponse> => {
    const response = await api.get(`/dialogs/${dialogGuid}`, {
      params: {
        ...(opts?.dialog_table ? { dialog_table: opts.dialog_table } : null),
        ...(opts?.storage_scope ? { storage_scope: opts.storage_scope } : null),
        ...(opts?.draft_guid ? { draft_guid: opts.draft_guid } : null),
      } as any,
    })
    return response.data
  },

  postRows: async (dialogGuid: string, payload: DialogRowsRequest, opts?: DialogTableOverrideOptions): Promise<DialogRowsResponse> => {
    const response = await api.post(`/dialogs/${dialogGuid}/rows`, payload, {
      params: {
        ...(opts?.dialog_table ? { dialog_table: opts.dialog_table } : null),
        ...(opts?.storage_scope ? { storage_scope: opts.storage_scope } : null),
        ...(opts?.draft_guid ? { draft_guid: opts.draft_guid } : null),
      } as any,
    })
    return response.data
  },

  getRecord: async (dialogGuid: string, recordUid: string, opts?: DialogTableOverrideOptions): Promise<DialogRecordResponse> => {
    const response = await api.get(`/dialogs/${dialogGuid}/record/${recordUid}`, {
      params: {
        ...(opts?.dialog_table ? { dialog_table: opts.dialog_table } : null),
        ...(opts?.storage_scope ? { storage_scope: opts.storage_scope } : null),
        ...(opts?.draft_guid ? { draft_guid: opts.draft_guid } : null),
      } as any,
    })
    return response.data
  },

  updateRecord: async (
    dialogGuid: string,
    recordUid: string,
    payload: DialogRecordUpdateRequest,
    opts?: DialogTableOverrideOptions
  ): Promise<DialogRecordResponse> => {
    const response = await api.put(`/dialogs/${dialogGuid}/record/${recordUid}`, payload, {
      params: {
        ...(opts?.dialog_table ? { dialog_table: opts.dialog_table } : null),
        ...(opts?.storage_scope ? { storage_scope: opts.storage_scope } : null),
        ...(opts?.draft_guid ? { draft_guid: opts.draft_guid } : null),
      } as any,
    })
    return response.data
  },

  startDraft: async (
    dialogGuid: string,
    payload: DialogDraftStartRequest,
    opts?: DialogTableOverrideOptions
  ): Promise<DialogDraftResponse> => {
    const response = await api.post(`/dialogs/${dialogGuid}/draft/start`, payload, {
      params: {
        ...(opts?.dialog_table ? { dialog_table: opts.dialog_table } : null),
        ...(opts?.storage_scope ? { storage_scope: opts.storage_scope } : null),
        ...(opts?.draft_guid ? { draft_guid: opts.draft_guid } : null),
      } as any,
    })
    return response.data
  },

  updateDraft: async (
    dialogGuid: string,
    draftId: string,
    payload: DialogDraftUpdateRequest,
    opts?: DialogTableOverrideOptions
  ): Promise<DialogDraftResponse> => {
    const response = await api.put(`/dialogs/${dialogGuid}/draft/${draftId}`, payload, {
      params: {
        ...(opts?.dialog_table ? { dialog_table: opts.dialog_table } : null),
        ...(opts?.storage_scope ? { storage_scope: opts.storage_scope } : null),
        ...(opts?.draft_guid ? { draft_guid: opts.draft_guid } : null),
      } as any,
    })
    return response.data
  },

  commitDraft: async (
    dialogGuid: string,
    draftId: string,
    payload: DialogDraftCommitRequest,
    opts?: DialogTableOverrideOptions
  ): Promise<DialogRecordResponse> => {
    const response = await api.post(`/dialogs/${dialogGuid}/draft/${draftId}/commit`, payload, {
      params: {
        ...(opts?.dialog_table ? { dialog_table: opts.dialog_table } : null),
        ...(opts?.storage_scope ? { storage_scope: opts.storage_scope } : null),
        ...(opts?.draft_guid ? { draft_guid: opts.draft_guid } : null),
      } as any,
    })
    return response.data
  },

  putLastCall: async (
    dialogGuid: string,
    recordUid: string | null,
    opts?: DialogTableOverrideOptions
  ): Promise<DialogLastCallResponse> => {
    const response = await api.put(
      `/dialogs/${dialogGuid}/last-call`,
      {
        record_uid: recordUid,
      },
      {
        params: {
          ...(opts?.dialog_table ? { dialog_table: opts.dialog_table } : null),
          ...(opts?.storage_scope ? { storage_scope: opts.storage_scope } : null),
          ...(opts?.draft_guid ? { draft_guid: opts.draft_guid } : null),
        } as any,
      }
    )
    return response.data
  },

  getUiState: async (dialogGuid: string, opts?: DialogTableOverrideOptions): Promise<DialogUiStateResponse> => {
    const response = await api.get(`/dialogs/${dialogGuid}/ui-state`, {
      params: {
        ...(opts?.dialog_table ? { dialog_table: opts.dialog_table } : null),
        ...(opts?.storage_scope ? { storage_scope: opts.storage_scope } : null),
        ...(opts?.draft_guid ? { draft_guid: opts.draft_guid } : null),
      } as any,
    })
    return response.data
  },

  putUiState: async (
    dialogGuid: string,
    payload: DialogUiStateUpdateRequest,
    opts?: DialogTableOverrideOptions
  ): Promise<DialogUiStateResponse> => {
    const response = await api.put(`/dialogs/${dialogGuid}/ui-state`, payload, {
      params: {
        ...(opts?.dialog_table ? { dialog_table: opts.dialog_table } : null),
        ...(opts?.storage_scope ? { storage_scope: opts.storage_scope } : null),
        ...(opts?.draft_guid ? { draft_guid: opts.draft_guid } : null),
      } as any,
    })
    return response.data
  },

  getCreateTableOptions: async (
    dialogGuid: string,
    opts?: DialogTableOverrideOptions
  ): Promise<DialogCreateTableOptionsResponse> => {
    const response = await api.get(`/dialogs/${dialogGuid}/create-table-options`, {
      params: {
        ...(opts?.dialog_table ? { dialog_table: opts.dialog_table } : null),
        ...(opts?.storage_scope ? { storage_scope: opts.storage_scope } : null),
        ...(opts?.draft_guid ? { draft_guid: opts.draft_guid } : null),
      } as any,
    })
    return response.data
  },
}

export const workflowDraftsAPI = {
  bootstrap: async (opts?: WorkflowDraftTableOptions): Promise<{ success: boolean; message: string }> => {
    const response = await api.post('/workflow-drafts/bootstrap', null, {
      params: {
        ...(opts?.draft_table ? { draft_table: opts.draft_table } : null),
      } as any,
    })
    return response.data
  },

  create: async (payload: WorkflowDraftCreateRequest): Promise<WorkflowDraftCreateResponse> => {
    const response = await api.post('/workflow-drafts/create', payload)
    return response.data
  },

  saveItem: async (
    draftGuid: string,
    payload: WorkflowDraftItemSaveRequest,
    opts?: WorkflowDraftTableOptions
  ): Promise<WorkflowDraftSaveItemResponse> => {
    const response = await api.post(`/workflow-drafts/${draftGuid}/items`, payload, {
      params: {
        ...(opts?.draft_table ? { draft_table: opts.draft_table } : null),
      } as any,
    })
    return response.data
  },

  load: async (draftGuid: string, opts?: WorkflowDraftTableOptions): Promise<WorkflowDraftLoadResponse> => {
    const response = await api.get(`/workflow-drafts/${draftGuid}`, {
      params: {
        ...(opts?.draft_table ? { draft_table: opts.draft_table } : null),
      } as any,
    })
    return response.data
  },

  listOpen: async (opts?: WorkflowDraftTableOptions): Promise<WorkflowDraftListOpenResponse> => {
    const response = await api.get('/workflow-drafts/list/open', {
      params: {
        ...(opts?.draft_table ? { draft_table: opts.draft_table } : null),
      } as any,
    })
    return response.data
  },

  validate: async (draftGuid: string, opts?: WorkflowDraftTableOptions): Promise<WorkflowDraftValidationResponse> => {
    const response = await api.post(`/workflow-drafts/${draftGuid}/validate`, null, {
      params: {
        ...(opts?.draft_table ? { draft_table: opts.draft_table } : null),
      } as any,
    })
    return response.data
  },

  ensureStep: async (
    draftGuid: string,
    payload: WorkflowDraftEnsureStepRequest
  ): Promise<WorkflowDraftEnsureStepResponse> => {
    const response = await api.post(`/workflow-drafts/${draftGuid}/ensure-step`, payload)
    return response.data
  },

  commitLive: async (
    draftGuid: string,
    payload: WorkflowDraftCommitLiveRequest
  ): Promise<WorkflowDraftCommitLiveResponse> => {
    const response = await api.post(`/workflow-drafts/${draftGuid}/commit-live`, payload)
    return response.data
  },
}

export const importDataAPI = {
  preview: async (payload: {
    dataset_uid: string
    table_name: string
    file: File
    sheet_name?: string
    has_headers?: boolean
    custom_headers?: string
    header_overrides?: Record<string, any>
  }): Promise<ImportPreviewResponse> => {
    const form = new FormData()
    form.append('dataset_uid', payload.dataset_uid)
    form.append('table_name', payload.table_name)
    if (payload.sheet_name) form.append('sheet_name', payload.sheet_name)
    if (typeof payload.has_headers === 'boolean') {
      form.append('has_headers', String(payload.has_headers))
    }
    if (payload.custom_headers) form.append('custom_headers', payload.custom_headers)
    if (payload.header_overrides) form.append('header_overrides', JSON.stringify(payload.header_overrides))
    form.append('file', payload.file)

    const response = await api.post('/import/preview', form, {
      headers: { 'Content-Type': 'multipart/form-data' },
    })
    return response.data
  },

  apply: async (payload: ImportApplyRequest): Promise<ImportApplyResponse> => {
    const response = await api.post('/import/apply', payload)
    return response.data
  },

  getDataset: async (payload: { dataset_uid: string; table_name: string }): Promise<ImportDatasetResponse> => {
    const response = await api.get(`/import/dataset/${payload.dataset_uid}`, {
      params: { table_name: payload.table_name },
    })
    return response.data
  },

  updateConfig: async (payload: ImportConfigUpdateRequest): Promise<ImportDatasetResponse> => {
    const response = await api.put('/import/config', payload)
    return response.data
  },

  clearData: async (payload: ImportClearRequest): Promise<ImportDatasetResponse> => {
    const response = await api.post('/import/clear', payload)
    return response.data
  },
}

export const systemdatenAPI = {
  getMenuCommands: async (opts?: { language?: string; dataset_uid?: string }): Promise<MenuCommandCatalog> => {
    const response = await api.get('/systemdaten/menu-commands', {
      params: opts,
    })
    return response.data
  },

  getText: async (opts: { dataset_uid: string; entry_key: string; group?: string; language?: string }): Promise<SystemdatenTextResponse> => {
    const response = await api.get('/systemdaten/text', {
      params: opts,
    })
    return response.data
  },

  getDropdown: async (opts: { table: string; dataset_uid: string; field: string; group?: string; language?: string }): Promise<SystemdatenDropdownResponse> => {
    const response = await api.get('/systemdaten/dropdown', {
      params: opts,
    })
    return response.data
  },

  getDropdownSource: async (opts: { dropdown_config: Record<string, any>; dropdown_source?: Record<string, any>; language?: string }): Promise<SystemdatenDropdownResponse> => {
    const response = await api.post('/systemdaten/dropdown-source', {
      dropdown_config: opts.dropdown_config,
      ...(opts.dropdown_source ? { dropdown_source: opts.dropdown_source } : null),
    }, {
      params: {
        ...(opts.language ? { language: opts.language } : null),
      } as any,
    })
    return response.data
  },

  getMenuConfigs: async (opts?: { dataset_uid?: string }): Promise<SystemdatenMenuConfigsResponse> => {
    const response = await api.get('/systemdaten/menu-configs', {
      params: opts,
    })
    return response.data
  },
}

export const lookupsAPI = {
  get: async (table: string, opts?: { q?: string; limit?: number; offset?: number }): Promise<LookupResponse> => {
    const response = await api.get(`/lookups/${table}`, { params: opts })
    return response.data
  },
}

export const menuEditorAPI = {
  getMenu: async (menuGuid: string): Promise<MenuRecordResponse> => {
    const response = await api.get(`/menu-editor/${menuGuid}`)
    return response.data
  },

  updateMenu: async (menuGuid: string, payload: MenuRecordUpdateRequest): Promise<MenuRecordResponse> => {
    const response = await api.put(`/menu-editor/${menuGuid}`, payload)
    return response.data
  },
}

export const controlDictAPI = {
  getControl: async (uid: string): Promise<ControlRecordResponse> => {
    const response = await api.get(`/control/${uid}`)
    return response.data
  },

  listControls: async (opts?: { modul_type?: string; table?: string; skip?: number; limit?: number }): Promise<ControlListResponse> => {
    const response = await api.get('/control/list-controls', { params: opts })
    return response.data
  },
}

// Export axios instance for backward compatibility
export const apiClient = api

/** Wirksamer Zugriff der Sitzung (Berechtigungskonzept): Rollen im angemeldeten Mandanten, Rechte, Modus */
export interface AccessMe {
  mandant: string
  roles: string[]
  system_roles: string[]
  mandant_roles: string[]
  rights: Record<string, string>
  unrestricted: boolean
  mode: string
  legacy: boolean
  apps?: string[]
  /** Anwendungsschlüssel → UID in `sys_anwendungen` (Ziel der Anwendungshilfe) */
  app_uids?: Record<string, string>
  start_menu?: string
}

/** Eintrag des Rechtekatalogs (`sys_rechte`) für Auswahlfelder */
export interface AccessRight {
  key: string
  kind: string | null
  labels: Record<string, string>
}

export const accessAPI = {
  me: async (): Promise<AccessMe> => (await api.get('/access/me')).data,
  rights: async (): Promise<AccessRight[]> => (await api.get('/access/rights')).data.rights,
  /** Auswahlliste der Berechtigungs-Controls (Rollen, Profile, Rechte, Anwendungen, Dimensionen) */
  catalog: async (source: string): Promise<AccessCatalogOption[]> => (await api.get(`/access/catalog/${encodeURIComponent(source)}`)).data.options,
}

export interface AccessCatalogOption {
  value: string
  label: string
  disabled?: boolean
}

/** Hilfe und Tooltips (Regel 1.27, `docs/specs/PDVM_HILFE_TOOLTIPS_SPEC_V1.md`) */
export type HelpTargetType = 'control' | 'frame' | 'frame_tab' | 'view' | 'dialog' | 'app' | 'menu' | 'chapter'
/** Tooltips gibt es nur fuer Menueeintraege und Aktionen (Spezifikation Abschnitt 3) */
export type TooltipTargetType = 'menu_item' | 'action'
export interface TooltipTarget {
  type: TooltipTargetType
  uid: string
  /** Menue-UID eines Menueeintrags (fuer Sichtbarkeit und Zuordnung) */
  context?: string
}

export interface HelpBlock {
  ID: string
  TYPE: 'h1' | 'h2' | 'h3' | 'p' | 'note' | 'important' | 'warning' | 'tip' | 'ul' | 'ol' | 'image' | 'code' | 'divider'
  TEXT?: string
  TITLE?: string
  VARIANT?: 'normal' | 'lead' | 'small'
  ITEMS?: string[]
  REF?: string
  ALT?: string
  CAPTION?: string
  WIDTH?: number
}

export interface HelpSection {
  source: 'system' | 'mandant'
  mode: 'base' | 'replace' | 'append'
  draft: boolean
  blocks: HelpBlock[]
}

export interface HelpResolved {
  exists: boolean
  language: string
  fallback: boolean
  title: string
  sections: HelpSection[]
  source: 'system' | 'mandant' | 'both' | 'none'
  draft: boolean
  type: string
  uid: string
  can_edit: { system: boolean; mandant: boolean }
  has_draft: boolean
}

export interface HelpEditContent {
  TITLE?: string
  BLOCKS?: HelpBlock[]
  MODE?: 'replace' | 'append'
  /** Tooltips: der Text */
  TEXT?: string
}

export interface HelpEditLanguage {
  main: HelpEditContent | null
  STATUS?: string | null
  VERSION?: string | null
  APPROVED_BY?: string | null
  APPROVED_AT?: string | null
  draft: (HelpEditContent & { STATUS?: string | null; UPDATED_BY?: string | null; UPDATED_AT?: string | null }) | null
}

export interface HelpEditScope {
  exists: boolean
  root: Record<string, any>
  languages: Record<string, HelpEditLanguage>
}

export interface HelpEditData {
  type: string
  uid: string
  languages: string[]
  default_language: string
  can_edit: { system: boolean; mandant: boolean }
  system: HelpEditScope
  mandant: HelpEditScope
}

export type HelpScope = 'system' | 'mandant'

/** Anwendungshilfe (Regel 1.27, Phase 6): Inhaltsverzeichnis, Felder einer Maske, Suche */
export interface HelpTocNode {
  title: string
  /** `null` bei reinen Gruppen (Untermenue) */
  type: HelpTargetType | null
  uid: string | null
  draft: boolean
  children: HelpTocNode[]
}
export interface HelpToc {
  language: string
  can_edit: { system: boolean; mandant: boolean }
  sections: Array<{ key: 'general' | 'apps'; nodes: HelpTocNode[] }>
}
export interface HelpSearchHit {
  type: HelpTargetType
  uid: string
  title: string
  snippet: string
  draft: boolean
  fallback: boolean
}
export interface HelpFieldEntry {
  uid: string
  title: string
  sections: HelpSection[]
  draft: boolean
  fallback: boolean
}
export type HelpCoverageState = 'missing' | 'draft' | 'approved'
export interface HelpCoverageCounts {
  total: number
  approved: number
  draft: number
  missing: number
  en_missing: number
}
export interface HelpCoverageRow {
  type: HelpTargetType
  uid: string
  name: string
  state: HelpCoverageState
  /** Stand je Sprache: `none`, `draft`, `approved`, `approved+draft` */
  de: string
  en: Record<string, string>
  has_mandant: boolean
}
export interface HelpCoverage {
  summary: Record<string, HelpCoverageCounts>
  targets: HelpCoverageRow[]
}

export interface HelpSaveLanguage {
  title: string
  blocks: HelpBlock[]
  mode?: 'replace' | 'append'
}

export const helpAPI = {
  get: async (type: HelpTargetType, uid: string, language: string, context?: string): Promise<HelpResolved> =>
    (await api.get(`/help/${encodeURIComponent(type)}/${encodeURIComponent(uid)}`, { params: { language, context } })).data,
  edit: async (type: HelpTargetType | TooltipTargetType, uid: string): Promise<HelpEditData> =>
    (await api.get(`/help/${encodeURIComponent(type)}/${encodeURIComponent(uid)}/edit`)).data,
  /** Speichert Entwürfe; `null` je Sprache entfernt den Entwurf der Sprache; `root` (Kapitel): PARENT, SORT, APP */
  save: async (
    scope: HelpScope, type: HelpTargetType, uid: string, languages: Record<string, HelpSaveLanguage | null>, root?: Record<string, any>,
  ): Promise<void> => {
    await api.put(`/help/${scope}/${encodeURIComponent(type)}/${encodeURIComponent(uid)}`, { languages, root })
  },
  approve: async (scope: HelpScope, type: HelpTargetType, uid: string, languages: string[]): Promise<void> => {
    await api.post(`/help/${scope}/${encodeURIComponent(type)}/${encodeURIComponent(uid)}/approve`, { languages })
  },
  /** „Zurück auf Standard“: entfernt den Mandantentext */
  resetMandant: async (type: HelpTargetType | TooltipTargetType, uid: string): Promise<boolean> =>
    (await api.delete(`/help/mandant/${encodeURIComponent(type)}/${encodeURIComponent(uid)}`)).data.removed,
  /** Inhaltsverzeichnis der Anwendungshilfe; `drafts` gilt nur mit Hilfe-Rolle */
  toc: async (language: string, drafts: boolean): Promise<HelpToc> => (await api.get('/help/toc', { params: { language, drafts } })).data,
  search: async (q: string, language: string, drafts: boolean): Promise<{ hits: HelpSearchHit[] }> =>
    (await api.get('/help/search', { params: { q, language, drafts } })).data,
  /** „Felder dieser Maske“: Hilfe der Felder eines Dialogs oder Frames in Frame-Reihenfolge */
  fields: async (type: 'dialog' | 'frame', uid: string, language: string, drafts: boolean): Promise<{ fields: HelpFieldEntry[] }> =>
    (await api.get(`/help/fields/${type}/${encodeURIComponent(uid)}`, { params: { language, drafts } })).data,
  /** Bericht fuer die Pflege: Ziele ohne Text, mit Entwurf (zur Pruefung) oder ohne englischen Text; nur mit Hilfe-Rolle */
  coverage: async (type?: HelpTargetType, state?: HelpCoverageState): Promise<HelpCoverage> =>
    (await api.get('/help/coverage', { params: { type, state } })).data,
  /** Tooltips gebuendelt; Schluessel der Antwort `<Typ>:<UID>` (UID klein geschrieben) */
  tooltips: async (targets: TooltipTarget[], language: string): Promise<Record<string, string>> => {
    const list = targets.map((t) => [t.type, t.uid, t.context].filter(Boolean).join(':')).join(',')
    return (await api.get('/help/tooltips', { params: { targets: list, language } })).data.tooltips
  },
  /** Speichert Tooltip-Texte je Sprache und gibt sie sofort frei (ein Aufruf); `null` entfernt den Entwurf der Sprache */
  saveTooltip: async (scope: HelpScope, target: TooltipTarget, texts: Record<string, string | null>): Promise<void> => {
    await api.put(`/help/tooltip/${scope}/${encodeURIComponent(target.type)}/${encodeURIComponent(target.uid)}`, {
      texts,
      approve: true,
      context: target.context,
    })
  },
  uploadImage: async (scope: HelpScope, file: File): Promise<{ uid: string; width: number; height: number; created: boolean }> => {
    const form = new FormData()
    form.append('scope', scope)
    form.append('file', file)
    return (await api.post('/help/image', form)).data
  },
  /** Bild mit Token laden (Blob-URL im Aufrufer) */
  imageBlob: async (uid: string): Promise<Blob> => (await api.get(`/help/image/${encodeURIComponent(uid)}`, { responseType: 'blob' })).data,
}

// Default export for backward compatibility
export default {
  auth: authAPI,
  tables: tablesAPI,
  menu: menuAPI,
  mandanten: mandantenAPI,
  gcs: gcsAPI,
  views: viewsAPI,
}
