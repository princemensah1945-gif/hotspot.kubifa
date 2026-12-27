/**
 * Devices API (`/api/v1/devices`).
 *
 * Mirrors `branches/service/branchService.ts`: one `apiFetch` wrapper call per
 * endpoint, cookie-based admin session, and typed payloads that match the
 * backend DTOs exactly (no password is ever returned by the API).
 */

import { ApiError, apiFetch } from '@/core/api/client'
import { apiUrl } from '@/core/api/config'

export type DeviceStatus = 'ACTIVE' | 'INACTIVE' | 'UNREACHABLE'
export type DeviceProtocol = 'binary' | 'rest'
export type RadiusStatus = 'PENDING' | 'REGISTERED' | 'MISMATCH' | 'MISSING'

export interface DeviceServiceRow {
  name: string
  port: number | null
  enabled: boolean
}

export interface Device {
  id: number
  public_id: string
  branch_id: number
  branch_name: string | null
  host_ip: string
  api_port: number
  protocol: DeviceProtocol
  os_version: string | null
  username: string
  capacity: number | null
  /** Shared RADIUS secret mirrored into the FreeRADIUS `nas` row. */
  nas_secret: string
  /** Address currently used as `nas.nasname`. */
  nas_address: string
  status: DeviceStatus
  radius_status: RadiusStatus
  last_check: string | null
  discovered_lan_ips: string[]
  discovered_hotspot_addresses: string[]
  discovered_services: DeviceServiceRow[]
  discovered_hotspot_subnets: HotspotSubnetInfo[]
  latency_ms: number | null
  created_at: string | null
  updated_at: string | null
}

export interface HotspotSubnetInfo {
  subnet: string
  gateway: string
  interface: string
  server_name: string
}

export interface DeviceSummary {
  total: number
  active: number
  unreachable: number
  inactive: number
}

export interface DeviceListResponse {
  items: Device[]
  total: number
  page: number
  page_size: number
  summary: DeviceSummary
}

export interface HealthStep {
  step: number
  name: string
  ok: boolean
  detail: string
  data: Record<string, unknown>
}

export interface HealthReport {
  device_id: number | null
  host_ip: string
  status: DeviceStatus
  ok: boolean
  checked_at: string
  passed_steps: number
  total_steps: number
  steps: HealthStep[]
}

export interface ProbeResult {
  report: HealthReport
  device: Device
}

export interface HotspotSession {
  session_id: string
  username: string
  ip_address: string | null
  mac_address: string | null
  uptime: string | null
  bytes_in: number | null
  bytes_out: number | null
  login_by: string | null
  data_used_in?: number | null
  data_used_out?: number | null
  data_used_bytes?: number | null
}

export interface ActiveSessionsResponse {
  device_id: number
  host_ip: string
  fetched_at: string
  total: number
  sessions: HotspotSession[]
}

export interface DeviceListParams {
  page?: number
  pageSize?: number
  branchId?: number
  status?: DeviceStatus
  search?: string
}

/* ------------------------------------------- infrastructure topology ---- */

export type InfrastructureDeviceType =
  | 'mikrotik_hap_ax3'
  | 'cudy_ax3000_outdoor_ap'
  | 'cudy_8port_managed_switch'
  | 'unmanaged_switch'
  | 'point_to_point'

export type TopologyStatus = 'ONLINE' | 'OFFLINE' | 'UNKNOWN'
export type ParentKind = 'router' | 'infrastructure'

export interface TopologyNode {
  key: string
  kind: 'router' | 'infrastructure'
  id: number
  name: string
  device_type: InfrastructureDeviceType
  device_type_label: string
  branch_id: number
  branch_name: string | null
  ip: string | null
  status: TopologyStatus
  latency_ms: number | null
  last_check: string | null
  parent_key: string | null
  parent_name: string | null
  parent_ip: string | null
}

export interface TopologyEdge {
  source: string
  target: string
  online: boolean
  status: TopologyStatus
}

export interface TopologyResponse {
  nodes: TopologyNode[]
  edges: TopologyEdge[]
}

export interface ReservedSubnetPool {
  subnet: string
  gateway: string
  interface: string | null
  server_name: string | null
  reserved_ips: string[]
  assigned_ips: string[]
  available_ips: string[]
}

export interface ReservedIpPool {
  branch_id: number
  branch_name: string | null
  router_id: number | null
  router_configured: boolean
  subnet: string | null
  gateway: string | null
  reserved_ips: string[]
  assigned_ips: string[]
  available_ips: string[]
  pools: ReservedSubnetPool[]
  message: string | null
}

export interface InfrastructureDeviceInput {
  name: string
  branch_id: number
  parent_kind: ParentKind
  parent_id: number
  device_type: InfrastructureDeviceType
  static_ip?: string | null
  adopt_existing?: boolean
}

export interface InfrastructureDeviceUpdateInput {
  name: string
  parent_kind: ParentKind
  parent_id: number
  device_type: InfrastructureDeviceType
  static_ip?: string | null
  adopt_existing?: boolean
}

export interface InfrastructureDevice {
  id: number
  public_id: string
  branch_id: number
  branch_name: string | null
  name: string
  device_type: InfrastructureDeviceType
  device_type_label: string
  static_ip: string | null
  parent_kind: ParentKind
  parent_id: number | null
  parent_key: string | null
  parent_name: string | null
  parent_ip: string | null
  status: TopologyStatus
  latency_ms: number | null
  last_check: string | null
  created_at: string | null
  updated_at: string | null
}

/* ------------------------------------------------------ hotspot templates -- */

export interface TemplateCatalog {
  local: string[]
  /** Router files, when `includeLive` was requested and FTP answered. */
  live: string[] | null
  live_error: string | null
}

export interface LocalTemplate {
  filename: string
  /** Raw local file - still contains `{{PORTAL_BASE_URL}}`. */
  content: string
  /** Same file with PORTAL_BASE_URL injected (what an upload pushes). */
  rendered: string
  portal_base_url: string
  byte_size: number
  line_count: number
  placeholder_count: number
}

export interface LiveTemplate {
  filename: string
  content: string
  byte_size: number
  line_count: number
  transfer_protocol: string
}

export interface TemplateUploadResult {
  filename: string
  bytes_written: number
  portal_base_url: string
  placeholder_count: number
  uploaded_at: string
}

/* ------------------------------------------- Local vs Live comparison ---- */

export type FileComparisonStatus = 'MATCH' | 'MISMATCH' | 'MISSING'

export interface TemplateComparison {
  filename: string
  name: string
  template_id: number | null
  /** MATCH = hashes equal, MISMATCH = differ, MISSING = absent on router. */
  status: FileComparisonStatus
  /** Raw local content (still contains `{{PORTAL_BASE_URL}}`). */
  local_content: string
  /** Local content with PORTAL_BASE_URL injected (what a push sends). */
  local_rendered: string
  local_hash: string
  local_md5: string
  live_content: string | null
  live_hash: string | null
  live_md5: string | null
  live_error: string | null
  local_bytes: number
  live_bytes: number | null
}

/* ------------------------------------------------- overview / interfaces -- */

export interface DeviceOverview {
  device_id: number
  host_ip: string
  api_port: number
  protocol: DeviceProtocol
  status: DeviceStatus
  radius_status: RadiusStatus
  last_check: string | null
  os_version: string | null
  identity: string | null
  board_name: string | null
  architecture: string | null
  uptime: string | null
  cpu_load: number | null
  cpu_count: number | null
  cpu_frequency: number | null
  free_memory: number | null
  total_memory: number | null
  temperature: number | null
  active_sessions: number
  capacity: number | null
  hotspot_addresses: string[]
  /** RouterOS licence level (`/system/license` -> nlevel). */
  license_level: number | null
  clock_date: string | null
  clock_time: string | null
  time_zone: string | null
  fetched_at: string
}

export interface NetworkInterface {
  name: string
  type: string
  running: boolean
  disabled: boolean
  mac_address: string | null
  mtu: number | null
  speed: string | null
  rx_bytes: number | null
  tx_bytes: number | null
  addresses: string[]
}

export interface DeviceInterfaces {
  device_id: number
  host_ip: string
  fetched_at: string
  total: number
  interfaces: NetworkInterface[]
}

export interface HotspotServer {
  name: string
  interface: string | null
  profile: string | null
  address_pool: string | null
  idle_timeout: string | null
  status: 'ACTIVE' | 'DISABLED'
}

export interface IpPool {
  name: string
  ranges: string | null
  comment: string | null
}

export interface DhcpLease {
  address: string | null
  mac_address: string | null
  host_name: string | null
  server: string | null
  status: string | null
  last_seen: string | null
}

export interface WalledGardenEntry {
  /** RouterOS `.id` (`*1A`) - required to delete the rule. */
  id: string | null
  action: 'ALLOW' | 'DENY'
  server: string | null
  destination: string | null
  port: string | null
  path: string | null
  comment: string | null
  hits: number | null
  origin: 'MANUAL' | 'DYNAMIC' | 'DISABLED'
}

export interface WalledGardenList {
  device_id: number
  host_ip: string
  fetched_at: string
  entries: WalledGardenEntry[]
}

export interface WalledGardenRuleInput {
  dst_host?: string
  dst_address?: string
  dst_port?: string
  path?: string
  action?: 'allow' | 'deny'
  comment?: string
}

export interface WirelessInterface {
  /** RouterOS `.id` - required for the enable/disable toggle. */
  id: string | null
  name: string
  ssid: string | null
  band: string | null
  frequency: string | null
  channel_width: string | null
  security_profile: string | null
  tx_power: string | null
  mode: string | null
  country: string | null
  mac_address: string | null
  disabled: boolean
  status: 'ACTIVE' | 'DISABLED'
}

export interface WirelessList {
  device_id: number
  host_ip: string
  fetched_at: string
  interfaces: WirelessInterface[]
}

export interface BackupFile {
  /** RouterOS `.id` - required to delete the file. */
  id: string | null
  name: string
  size: number | null
  created: string | null
  type: string
}

export interface BackupList {
  device_id: number
  host_ip: string
  fetched_at: string
  files: BackupFile[]
}

export interface LogEntry {
  id: string
  time: string | null
  topic: string
  message: string
  severity: 'info' | 'warning' | 'error' | 'critical' | 'debug'
}

export interface LogList {
  device_id: number
  host_ip: string
  fetched_at: string
  total: number
  entries: LogEntry[]
}

export interface HotspotNetwork {
  device_id: number
  host_ip: string
  fetched_at: string
  servers: HotspotServer[]
  pools: IpPool[]
  leases: DhcpLease[]
  walled_garden: WalledGardenEntry[]
}

/** Credentials + transport of a router, without any persistence. */
export interface DeviceConnectionInput {
  host_ip: string
  username: string
  password: string
  protocol?: DeviceProtocol
  api_port?: number
  nas_secret?: string
  branch_name?: string
}

export interface DeviceInput extends DeviceConnectionInput {
  branch_id: number
  capacity?: number | null
  /** Run the 7-step gate before saving. */
  probe?: boolean
}

export interface DeviceUpdateInput {
  branch_id?: number
  host_ip?: string
  username?: string
  password?: string
  protocol?: DeviceProtocol
  api_port?: number
  capacity?: number | null
  nas_secret?: string
  branch_name?: string
  probe?: boolean
}

function toQuery(params: DeviceListParams): string {
  const query = new URLSearchParams()
  if (params.page !== undefined) query.set('page', String(params.page))
  if (params.pageSize !== undefined) query.set('page_size', String(params.pageSize))
  if (params.branchId !== undefined) query.set('branch_id', String(params.branchId))
  if (params.status) query.set('status', params.status)
  if (params.search) query.set('search', params.search)

  const value = query.toString()
  return value ? `?${value}` : ''
}

export const deviceService = {
  list(params: DeviceListParams = {}, signal?: AbortSignal): Promise<DeviceListResponse> {
    return apiFetch<DeviceListResponse>(`/devices${toQuery(params)}`, { signal })
  },

  get(id: number): Promise<Device> {
    return apiFetch<Device>(`/devices/${id}`)
  },

  /** URL-safe, non-sequential identifier used by the details route. */
  getByPublicId(publicId: string, signal?: AbortSignal): Promise<Device> {
    return apiFetch<Device>(
      `/devices/by-public-id/${encodeURIComponent(publicId)}`,
      { signal },
    )
  },

  /** Probe credentials that are not saved yet (also used by the form). */
  testConnection(input: DeviceConnectionInput): Promise<HealthReport> {
    return apiFetch<HealthReport>('/devices/test-connection', {
      method: 'POST',
      body: input,
    })
  },

  create(input: DeviceInput): Promise<Device> {
    return apiFetch<Device>('/devices', { method: 'POST', body: input })
  },

  update(id: number, input: DeviceUpdateInput): Promise<Device> {
    return apiFetch<Device>(`/devices/${id}`, { method: 'PUT', body: input })
  },

  /** Full health check + auto-discovery, persisted on the server. */
  probe(id: number): Promise<ProbeResult> {
    return apiFetch<ProbeResult>(`/devices/${id}/probe`, { method: 'POST' })
  },

  sessions(id: number, signal?: AbortSignal): Promise<ActiveSessionsResponse> {
    return apiFetch<ActiveSessionsResponse>(`/devices/${id}/sessions`, { signal })
  },

  /** Live router facts for the details header + overview grid. */
  overview(id: number, signal?: AbortSignal): Promise<DeviceOverview> {
    return apiFetch<DeviceOverview>(`/devices/${id}/overview`, { signal })
  },

  interfaces(id: number, signal?: AbortSignal): Promise<DeviceInterfaces> {
    return apiFetch<DeviceInterfaces>(`/devices/${id}/interfaces`, { signal })
  },

  /** Hotspot servers, IP pools, DHCP leases and walled garden in one call. */
  hotspotNetwork(id: number, signal?: AbortSignal): Promise<HotspotNetwork> {
    return apiFetch<HotspotNetwork>(`/devices/${id}/hotspot-network`, { signal })
  },

  walledGarden(id: number, signal?: AbortSignal): Promise<WalledGardenList> {
    return apiFetch<WalledGardenList>(`/devices/${id}/walled-garden`, { signal })
  },

  /** Pushes a new rule to the router (`/ip/hotspot/walled-garden/add`). */
  addWalledGardenRule(
    id: number,
    input: WalledGardenRuleInput,
  ): Promise<WalledGardenEntry> {
    return apiFetch<WalledGardenEntry>(`/devices/${id}/walled-garden`, {
      method: 'POST',
      body: input,
    })
  },

  deleteWalledGardenRule(id: number, ruleId: string): Promise<null> {
    return apiFetch<null>(
      `/devices/${id}/walled-garden/${encodeURIComponent(ruleId)}`,
      { method: 'DELETE' },
    )
  },

  wireless(id: number, signal?: AbortSignal): Promise<WirelessList> {
    return apiFetch<WirelessList>(`/devices/${id}/wireless`, { signal })
  },

  /** `/interface/set disabled=...` on the router. */
  setWirelessEnabled(
    id: number,
    interfaceId: string,
    enabled: boolean,
  ): Promise<null> {
    return apiFetch<null>(
      `/devices/${id}/wireless/${encodeURIComponent(interfaceId)}/toggle`,
      { method: 'POST', body: { enabled } },
    )
  },

  backups(id: number, signal?: AbortSignal): Promise<BackupList> {
    return apiFetch<BackupList>(`/devices/${id}/backups`, { signal })
  },

  /** Creates a binary backup on the router and returns the refreshed list. */
  createBackup(id: number, name?: string): Promise<BackupList> {
    return apiFetch<BackupList>(`/devices/${id}/backups`, {
      method: 'POST',
      body: name ? { name } : {},
    })
  },

  deleteBackup(id: number, fileId: string): Promise<null> {
    return apiFetch<null>(
      `/devices/${id}/backups/${encodeURIComponent(fileId)}`,
      { method: 'DELETE' },
    )
  },

  /** Router log buffer, newest first. */
  logs(id: number, limit = 200, signal?: AbortSignal): Promise<LogList> {
    return apiFetch<LogList>(`/devices/${id}/logs?limit=${limit}`, { signal })
  },

  /* ---------------------------------------------------- hotspot templates -- */

  /** Local template names; pass `includeLive` to also ask the router. */
  files(id: number, includeLive = false, signal?: AbortSignal): Promise<TemplateCatalog> {
    const query = includeLive ? '?include_live=true' : ''
    return apiFetch<TemplateCatalog>(`/devices/${id}/files${query}`, { signal })
  },

  /**
   * Compare every local template with the live file on the router.
   * Returns the MATCH / MISMATCH / MISSING verdict plus both hashes/contents.
   */
  compareFiles(id: number, signal?: AbortSignal): Promise<TemplateComparison[]> {
    return apiFetch<TemplateComparison[]>(`/devices/${id}/files/hotspot`, { signal })
  },

  localTemplate(id: number, filename: string, signal?: AbortSignal): Promise<LocalTemplate> {
    return apiFetch<LocalTemplate>(
      `/devices/${id}/files/local/${encodeURIComponent(filename)}`,
      { signal },
    )
  },

  liveTemplate(id: number, filename: string, signal?: AbortSignal): Promise<LiveTemplate> {
    return apiFetch<LiveTemplate>(
      `/devices/${id}/files/hotspot/${encodeURIComponent(filename)}`,
      { signal },
    )
  },

  /** Injects PORTAL_BASE_URL server-side and uploads over FTP/SFTP. */
  uploadTemplate(id: number, filename: string): Promise<TemplateUploadResult> {
    return apiFetch<TemplateUploadResult>(
      `/devices/${id}/files/hotspot/${encodeURIComponent(filename)}`,
      { method: 'POST' },
    )
  },

  deactivate(id: number): Promise<Device> {
    return apiFetch<Device>(`/devices/${id}/deactivate`, { method: 'POST' })
  },

  remove(id: number): Promise<null> {
    return apiFetch<null>(`/devices/${id}`, { method: 'DELETE' })
  },

  /* ------------------------------------------- infrastructure topology -- */

  topology(branchId?: number, signal?: AbortSignal): Promise<TopologyResponse> {
    const query = branchId ? `?branch_id=${branchId}` : ''
    return apiFetch<TopologyResponse>(`/devices/topology${query}`, { signal })
  },

  reservedIps(
    branchId: number,
    routerId?: number,
    signal?: AbortSignal,
  ): Promise<ReservedIpPool> {
    const query = new URLSearchParams({ branch_id: String(branchId) })
    if (routerId) query.set('router_id', String(routerId))
    return apiFetch<ReservedIpPool>(`/devices/reserved-ips?${query.toString()}`, {
      signal,
    })
  },

  createInfrastructure(input: InfrastructureDeviceInput): Promise<InfrastructureDevice> {
    return apiFetch<InfrastructureDevice>('/devices/infrastructure', {
      method: 'POST',
      body: input,
    })
  },

  updateInfrastructure(
    deviceId: number,
    input: InfrastructureDeviceUpdateInput,
  ): Promise<InfrastructureDevice> {
    return apiFetch<InfrastructureDevice>(`/devices/infrastructure/${deviceId}`, {
      method: 'PUT',
      body: input,
    })
  },

  removeInfrastructure(deviceId: number): Promise<null> {
    return apiFetch<null>(`/devices/infrastructure/${deviceId}`, {
      method: 'DELETE',
    })
  },
}

/** Absolute URL for a backup download (browser sends the session cookie). */
export function backupDownloadUrl(deviceId: number, filename: string): string {
  return apiUrl(
    `/devices/${deviceId}/backups/${encodeURIComponent(filename)}/download`,
  )
}

/** Human-friendly error text for banners and modal alerts. */
export function deviceErrorMessage(error: unknown): string {
  if (error instanceof ApiError) return error.message
  return 'Something went wrong. Please try again.'
}
