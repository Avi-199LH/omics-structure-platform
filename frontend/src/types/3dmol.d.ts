/**
 * Minimal type declaration for 3Dmol.js.
 *
 * The package ships type definitions, but they are not reachable through the
 * deep import path the viewer uses (`3dmol/build/3Dmol.js`), which is the one
 * that resolves cleanly under Vite. Rather than widen the whole module to
 * `any`, this declares only the surface the viewer actually touches.
 */
declare module '3dmol/build/3Dmol.js' {
  export interface GLModel {
    selectedAtoms(selection: Record<string, unknown>): unknown[]
  }

  export interface GLViewer {
    addModel(data: string, format: string): GLModel
    getModel(index?: number): GLModel | undefined
    setStyle(selection: Record<string, unknown>, style: Record<string, unknown>): void
    zoomTo(): void
    render(): void
    clear(): void
  }

  export function createViewer(
    element: HTMLElement | string,
    config?: Record<string, unknown>,
  ): GLViewer
}
