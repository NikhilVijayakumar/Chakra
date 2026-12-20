// The Knowledge menu of a product app (NaradaSutra, Vani, KathaSutra, ChitraKathaSutra...): the same workspace Dhi has (layers, knowledge, memory, chat, harness, analysis) for one company, showing the company's
// common stores and this app's own. Dhi shows every app's. The graph is narrowed by Chakra itself to what the calling app may see (the common nodes, its own, and every employee), and the harness and model
// an app picks are its own (`knowledge.flow-choose` keeps them apart for each app). The app's own knowledge menu (inside its other pages) is its own design.
import { KnowledgeWorkspace } from './KnowledgeWorkspace'
import type { KnowledgeSend } from './KnowledgeWorkspace'

/** The stores of a company that every app reads. */
export const COMMON_STORES = ['common', 'company', 'operations', 'team', 'products']

/** `app` is the calling app's slug (`naradasutra`), `company` the Dhi company whose knowledge it shows (`CO001`), `send` how the app reaches Chakra: omit it inside a Chakra window, where `window.chakra` is the way. */
export const AppKnowledge = ({ app, company, send }: { app: string; company: string; send?: KnowledgeSend }) => (
  <KnowledgeWorkspace app={company} stores={[...COMMON_STORES, `app-${app}`]} send={send} />
)
