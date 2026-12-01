/**
 * "Send to ComfyUI" for models that are not LoRAs: a checkpoint or another model writes its relative file path into a matching
 * loader widget, an embedding appends `embedding:<name>` to a prompt node. Both go through
 * POST /api/lm/update-node-widget; the node list comes from GET /api/lm/get-registry.
 */

import type { LibraryPrefix, ModelItem } from '@/api/types'

export type ModelSendTarget = { kind: 'widget'; widget: string } | { kind: 'text'; text: string }

/**
 * Loader widget per sub-type of the Other models library. The classic page has no send for these (it shows
 * "not implemented"); the names are the ones of ComfyUI's core loaders (VAELoader, UpscaleModelLoader, CLIPLoader,
 * CLIPVisionLoader, ControlNetLoader).
 */
const OTHER_WIDGETS: Record<string, string> = {
  vae: 'vae_name',
  upscaler: 'model_name',
  text_encoder: 'clip_name',
  clip_vision: 'clip_name',
  controlnet: 'control_net_name',
}

/** Libraries whose models can be sent as a file name or prompt text (the LoRA send has its own path). */
export const MODEL_SEND_PREFIXES: LibraryPrefix[] = ['checkpoints', 'embeddings', 'other']

export function basename(path: string): string {
  return path.split(/[\\/]/).pop() ?? path
}

/** What a send writes, or null when the model has no node to send to (an Other sub-type without a loader). */
export function modelSendTarget(prefix: LibraryPrefix, item: Pick<ModelItem, 'file_name' | 'folder' | 'sub_type'>): ModelSendTarget | null {
  if (prefix === 'checkpoints') return { kind: 'widget', widget: item.sub_type?.toLowerCase() === 'diffusion_model' ? 'unet_name' : 'ckpt_name' }
  if (prefix === 'embeddings') return { kind: 'text', text: `embedding:${item.folder ? `${item.folder}/` : ''}${item.file_name}` }
  const widget = prefix === 'other' ? OTHER_WIDGETS[item.sub_type ?? ''] : undefined
  return widget ? { kind: 'widget', widget } : null
}

/**
 * The value a loader widget lists for the file: the entry of `relative_paths` (the library's search) that ends in
 * the same file name, else the folder and file name of the library item (the classic UI took the first hit, which
 * can be another model with a similar name).
 */
export function pickRelativePath(relativePaths: string[], item: Pick<ModelItem, 'file_path' | 'folder'>): string {
  const fileName = basename(item.file_path)
  return relativePaths.find((path) => basename(path) === fileName) ?? (item.folder ? `${item.folder}/${fileName}` : fileName)
}
