import type { Menu, MenuCategory, MenuItem } from '../models/Menu.ts';
import { pageData } from './pageData.ts';

interface RawMenuItem {
  label: string;
  recipe_slug: string | null;
}

interface RawMenuCategory {
  name: string;
  items: RawMenuItem[];
}

interface RawMenu {
  categories: RawMenuCategory[];
}

function mapItem(raw: RawMenuItem): MenuItem {
  return { label: raw.label, recipeSlug: raw.recipe_slug };
}

function mapCategory(raw: RawMenuCategory): MenuCategory {
  return { name: raw.name, items: raw.items.map(mapItem) };
}

const embeddedMenu: Menu | null = pageData.categories ? { categories: pageData.categories.map(mapCategory) } : null;

// Cached for the lifetime of the page session (cleared on a full reload); shared, so not tied to a caller's AbortSignal
let cachedMenu: Promise<Menu> | null = embeddedMenu && Promise.resolve(embeddedMenu);

async function fetchMenu(): Promise<Menu> {
  const response = await fetch('/api/menu/');
  const raw: RawMenu = await response.json();
  return { categories: raw.categories.map(mapCategory) };
}

export const MenuRepository = {
  embeddedMenu,

  getMenu(): Promise<Menu> {
    if (!cachedMenu) {
      cachedMenu = fetchMenu().catch((error) => {
        cachedMenu = null;
        throw error;
      });
    }
    return cachedMenu;
  },
};
