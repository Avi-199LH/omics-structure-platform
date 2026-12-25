/**
 * The primary sections, in workflow order.
 *
 * The order is the scientific workflow itself: data in, pathways, proteins,
 * then ligands. A researcher reading the sidebar top to bottom is reading the
 * analysis pipeline.
 *
 * Molecular docking and report export were deliberately cut from scope. They
 * are not listed here, because a navigation item that leads nowhere is the
 * same problem as a button that only looks functional. The Documentation
 * section says plainly what is not included and why.
 *
 * `requires` names the capability (from /health/capabilities) a section needs.
 * A section whose capability is missing is still shown, but disabled with the
 * server's reason, rather than hidden or left to fail on click.
 */
export interface NavItem {
  path: string
  label: string
  description: string
  requires?: 'docking_engine' | 'chemistry' | 'database'
}

export const NAV_ITEMS: NavItem[] = [
  { path: '/', label: 'Overview', description: 'Analysis summary and history' },
  { path: '/omics', label: 'Omics Analysis', description: 'Input and map identifiers', requires: 'database' },
  { path: '/pathways', label: 'Pathway Explorer', description: 'Interactive KEGG maps' },
  { path: '/proteins', label: 'Protein Structure', description: 'Experimental and predicted structures' },
  { path: '/ligands', label: 'Ligand Analysis', description: 'Compounds and descriptors', requires: 'chemistry' },
  { path: '/documentation', label: 'Documentation', description: 'Methods, sources and limitations' },
  { path: '/settings', label: 'Settings', description: 'Organism and analysis parameters' },
]
