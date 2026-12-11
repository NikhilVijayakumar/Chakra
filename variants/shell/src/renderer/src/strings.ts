import { defaultStrings } from '@nikhilvijayakumar/chakra-ui'
import type { Strings } from '@nikhilvijayakumar/chakra-ui'
import { brand } from './brand'

/** The window's texts: Chakra's, with the application's own wording where it differs. */
export const strings: Strings = { ...defaultStrings, launcherTitle: brand.name }

export const tagline = brand.tagline
