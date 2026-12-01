# Third-party notices

MooBox itself is MIT licensed ([LICENSE](LICENSE)). This file lists what is bundled into the files that are committed in this pack.
The Python side (`manager/`, the nodes) bundles nothing: it uses packages that ComfyUI installs (aiohttp, PyYAML and others).

MooBox LM was inspired by ComfyUI-Lora-Manager by willmiao.

## `ui/dist` (the built web app)

The runtime packages of `ui/package.json` and their own runtime dependencies, as resolved in `ui/bun.lock`
(versions of the last build; the license field is the one in each package's `package.json`).
The list comes from the dependency tree, not from reading the bundle, so a package that is tree-shaken out may still be listed.
The full license texts and copyright lines are in each package's repository and in `ui/node_modules/<name>/LICENSE` after `bun install`.
`[OWNER REVIEW]`: decide whether the texts and copyright lines are to be copied into this file or into `ui/dist` before a release.

| Package | Version | License |
| --- | --- | --- |
| vue, @vue/runtime-dom, @vue/runtime-core, @vue/reactivity, @vue/shared | 3.5.26 | MIT |
| vue-router, @vue/devtools-api | 4.5.1, 6.6.4 | MIT |
| @vueuse/core, @vueuse/shared, @vueuse/metadata, @types/web-bluetooth | 13.9.0, 0.0.21 | MIT |
| reka-ui | 2.11.0 | MIT |
| @floating-ui/core, dom, utils, vue | 1.8.0, 1.8.0, 0.2.12, 2.0.1 | MIT |
| @tanstack/vue-virtual, @tanstack/virtual-core | 3.13.54, 3.19.13 | MIT |
| @internationalized/date, @internationalized/number | 3.12.4, 3.6.9 | Apache-2.0 |
| @swc/helpers | 0.5.24 | Apache-2.0 |
| class-variance-authority | 0.7.1 | Apache-2.0 |
| clsx | 2.1.1 | MIT |
| tailwind-merge | 3.7.0 | MIT |
| aria-hidden | 1.2.6 | MIT |
| defu, ohash | 6.1.7, 2.0.12 | MIT |
| tslib | 2.9.1 | 0BSD |

Tailwind CSS 4.3.5 (MIT) generated the style sheet at build time; the build tools (Vite, Vue's compiler, TypeScript, vitest) are not part of the output.

## Fonts

`ui/src/assets/fonts/` and `ui/dist/assets/*.woff2`: Geist and Geist Mono, variable, Latin subset, from `@fontsource-variable/geist` and
`@fontsource-variable/geist-mono` 5.3.0, SIL Open Font License 1.1 (text: [ui/src/assets/fonts/OFL.txt](ui/src/assets/fonts/OFL.txt)).

## Icons, images and other artwork

`[OWNER REVIEW]` `ui/public/favicon.svg` and any icon paths drawn in `ui/src` were not checked for their origin. Confirm that they are the
owner's own work, or name their source and license here.

## Example workflow

`example_workflows/` holds a workflow written for this pack. `[OWNER REVIEW]` confirm that it embeds no third-party content.
