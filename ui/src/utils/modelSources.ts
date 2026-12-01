/**
 * External model sites a model can be linked to (Hugging Face, ModelScope, TensorArt, OpenModelDB). Mirrors
 * the manager's model source registry for URL recognition; the backend re-checks the URL strictly.
 */

import type { ModelItem } from '@/api/types'

export interface ModelSourceSite {
  platform: string
  label: string
  example: string
  /** Matches a model page URL; group 1 is the id. */
  pattern: RegExp
  /** Matches a file URL (`blob` or `resolve`): groups are the id, the revision and the file path. Null: no per-file page or no download. */
  filePattern: RegExp | null
  /** Repositories of this site can be downloaded (TensorArt links are for browsing only). */
  download: boolean
  /** The agent can read the model page (Hugging Face, ModelScope and OpenModelDB). */
  enrich: boolean
  canonical: (id: string) => string
}

export const MODEL_SOURCE_SITES: ModelSourceSite[] = [
  {
    platform: 'huggingface',
    label: 'Hugging Face',
    example: 'https://huggingface.co/user/repo',
    pattern: /^https?:\/\/(?:www\.)?huggingface\.co\/([^/?#\s]+\/[^/?#\s]+)/i,
    filePattern: /^https?:\/\/(?:www\.)?huggingface\.co\/([^/?#\s]+\/[^/?#\s]+)\/(?:resolve|blob)\/([^/?#\s]+)\/([^?#]+)/i,
    download: true,
    enrich: true,
    canonical: (id) => `https://huggingface.co/${id}`,
  },
  {
    platform: 'modelscope',
    label: 'ModelScope',
    example: 'https://modelscope.cn/models/user/repo',
    pattern: /^https?:\/\/(?:www\.)?modelscope\.(?:cn|com)\/models\/([^/?#\s]+\/[^/?#\s]+)/i,
    filePattern: /^https?:\/\/(?:www\.)?modelscope\.(?:cn|com)\/models\/([^/?#\s]+\/[^/?#\s]+)\/resolve\/([^/?#\s]+)\/([^?#]+)/i,
    download: true,
    enrich: true,
    canonical: (id) => `https://modelscope.cn/models/${id}`,
  },
  {
    platform: 'modelscope-ai',
    label: 'ModelScope (International)',
    example: 'https://www.modelscope.ai/models/user/repo',
    pattern: /^https?:\/\/(?:www\.)?modelscope\.ai\/models\/([^/?#\s]+\/[^/?#\s]+)/i,
    filePattern: null,
    download: false,
    enrich: false,
    canonical: (id) => `https://www.modelscope.ai/models/${id}`,
  },
  {
    platform: 'tensorart',
    label: 'TensorArt',
    example: 'https://tensor.art/models/827823520299086029',
    pattern: /^https?:\/\/(?:www\.)?(?:tensor\.art|tusi\.cn)\/models\/(\d+)/i,
    filePattern: null,
    download: false,
    enrich: false,
    canonical: (id) => `https://tensor.art/models/${id}`,
  },
  {
    platform: 'openmodeldb',
    label: 'OpenModelDB',
    example: 'https://openmodeldb.info/models/4x-UltraSharp',
    pattern: /^https?:\/\/(?:www\.)?openmodeldb\.info\/models\/([A-Za-z0-9_][A-Za-z0-9_.-]*)/i,
    filePattern: null,
    download: true,
    enrich: true,
    canonical: (id) => `https://openmodeldb.info/models/${id}`,
  },
]

/** A bare `user/repo` has always meant Hugging Face. */
const BARE_REPO = /^[A-Za-z0-9_.-]+\/[A-Za-z0-9_.-]+$/

export interface ParsedModelSource {
  platform: string
  label: string
  id: string
  /** The canonical page URL, what the backend stores. */
  url: string
}

export function parseModelSourceUrl(input: string): ParsedModelSource | null {
  const text = input.trim()
  if (!text) return null
  const bare = BARE_REPO.test(text) ? `https://huggingface.co/${text}` : text
  for (const site of MODEL_SOURCE_SITES) {
    const match = bare.match(site.pattern)
    if (match) return { platform: site.platform, label: site.label, id: match[1], url: site.canonical(match[1]) }
  }
  return null
}

export interface SourceDownloadTarget {
  platform: string
  label: string
  /** Repository id (`owner/name`; a flat id on OpenModelDB). */
  repo: string
  /** Set for a file URL: the file is preselected and listed even when it is not a weight file. */
  filename?: string
  revision?: string
}

/**
 * What a download input names: a file URL, a repository page or a bare `user/repo` (Hugging Face) of a site that
 * supports downloads. Null for anything else (Civitai input, TensorArt, unknown sites). The file URL is tried first
 * because the repository pattern matches its prefix.
 */
export function parseSourceDownload(input: string): SourceDownloadTarget | null {
  const text = input.trim()
  if (!text || /\s/.test(text)) return null
  for (const site of MODEL_SOURCE_SITES) {
    const match = site.download && site.filePattern ? text.match(site.filePattern) : null
    if (match) {
      let filename = match[3]
      try {
        filename = decodeURIComponent(filename)
      } catch {
        /* keep the raw path */
      }
      return { platform: site.platform, label: site.label, repo: match[1], revision: match[2], filename }
    }
  }
  const page = parseModelSourceUrl(text)
  const site = page && MODEL_SOURCE_SITES.find((entry) => entry.platform === page.platform)
  return page && site?.download ? { platform: page.platform, label: page.label, repo: page.id } : null
}

function hostOf(url: string): string {
  try {
    return new URL(url).hostname
  } catch {
    return url
  }
}

export interface ItemSource {
  url: string
  label: string
}

/** The source a model is linked to (`source_url`, or the legacy `hf_url`), with the site's name; null when none. */
export function itemSource(item: Pick<ModelItem, 'source_url' | 'source_platform' | 'hf_url'>): ItemSource | null {
  const url = (item.source_url || item.hf_url || '').trim()
  if (!url) return null
  const platform = (item.source_platform || '').trim().toLowerCase()
  const site = MODEL_SOURCE_SITES.find((entry) => entry.platform === platform) ?? MODEL_SOURCE_SITES.find((entry) => entry.pattern.test(url))
  return { url, label: site?.label || platform || hostOf(url) }
}

export type EnrichmentState = { state: 'ok' } | { state: 'noSource' } | { state: 'unsupported'; label: string }

/** Whether the agent can enrich this model: it must be linked to a source whose page the agent reads. */
export function enrichmentState(item: Pick<ModelItem, 'source_url' | 'source_platform' | 'hf_url'>): EnrichmentState {
  const source = itemSource(item)
  if (!source) return { state: 'noSource' }
  const platform = (item.source_platform || '').trim().toLowerCase()
  const site = MODEL_SOURCE_SITES.find((entry) => entry.platform === platform) ?? MODEL_SOURCE_SITES.find((entry) => entry.pattern.test(source.url))
  if (!site) return { state: 'noSource' }
  return site.enrich ? { state: 'ok' } : { state: 'unsupported', label: site.label }
}
