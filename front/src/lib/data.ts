/** Claves de la caché y ganchos de datos compartidos entre páginas. */
import {listAlerts} from '../api/alerts';
import {getSummary, listReadings} from '../api/overview';
import {getHistory, getProduct, listProducts} from '../api/products';
import type {Alert, HistoryPoint, Product, Reading, Summary} from '../api/types';
import {getResource, invalidate, revalidate, seed, useResource} from './cache';

export const KEYS = {
  products: 'products',
  summary: 'summary',
  alerts: 'alerts',
  stores: 'stores',
  sessions: 'sessions',
  admin: 'admin',
  product: (id: number) => `product:${id}`,
  history: (id: number) => `history:${id}`,
  readings: (limit: number, productId?: number) => `readings:${productId ?? 'all'}:${limit}`,
};

export const useProducts = (enabled = true) =>
  useResource<Product[]>(KEYS.products, () => listProducts(), {enabled, freshFor: 5_000});

export const useSummary = (enabled = true) =>
  useResource<Summary>(KEYS.summary, () => getSummary(), {enabled, freshFor: 5_000});

const ALERTS_FRESH_FOR = 15_000;

export const useAlerts = (enabled = true) =>
  useResource<Alert[]>(KEYS.alerts, () => listAlerts(), {enabled, freshFor: ALERTS_FRESH_FOR});

/**
 * La barra lateral no se vuelve a montar al navegar (`transition:persist`): tras cada página se
 * piden las alertas si tienen más de 15 s, para que la insignia cuente las que ha creado el worker.
 */
export function refreshAlertsIfStale(now = Date.now()): void {
  if (now - getResource(KEYS.alerts).updatedAt < ALERTS_FRESH_FOR) return;
  revalidate(KEYS.alerts, () => listAlerts()).catch(() => undefined);
}

/** Un producto: `GET /api/products/{id}`, sembrado con la lista si ya se tenía (pinta al instante). */
export function useProduct(id: number | null) {
  const key = id === null ? null : KEYS.product(id);
  if (key && id !== null && !getResource(key).updatedAt) {
    const fromList = getResource<Product[]>(KEYS.products).data?.find((p) => p.id === id);
    if (fromList && !getResource(key).data) seed(key, fromList);
  }
  return useResource<Product>(key, () => getProduct(id!), {freshFor: 5_000});
}

export const useHistory = (id: number | null, enabled = true) =>
  useResource<HistoryPoint[]>(id === null ? null : KEYS.history(id), () => getHistory(id!), {
    enabled,
    freshFor: 30_000,
  });

export const useReadings = (limit: number, productId?: number, enabled = true) =>
  useResource<Reading[]>(KEYS.readings(limit, productId), () => listReadings({limit, productId}), {
    enabled,
    freshFor: 5_000,
  });

/**
 * Tras comprobar, añadir, editar o borrar: lo que depende de los precios queda caducado; lo
 * que está en pantalla (también la insignia de alertas de la barra lateral) se pide ya.
 */
export function refreshAfterChange(productId?: number): void {
  invalidate('readings', 'alerts', 'summary', 'products', 'admin');
  if (productId !== undefined) invalidate(KEYS.history(productId), KEYS.product(productId));
}
