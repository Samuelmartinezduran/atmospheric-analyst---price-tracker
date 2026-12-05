import {afterEach, describe, expect, it} from 'vitest';
import {clearCache, getResource, invalidate, mutate, revalidate, subscribe} from './cache';

function deferred<T>() {
  let resolve!: (value: T) => void;
  const promise = new Promise<T>((r) => (resolve = r));
  return {promise, resolve};
}

const flush = () => new Promise((r) => setTimeout(r, 0));

afterEach(() => clearCache());

describe('caché con peticiones en vuelo', () => {
  it('varias islas que piden lo mismo a la vez comparten la petición', async () => {
    let calls = 0;
    const fetcher = () => {
      calls += 1;
      return Promise.resolve('dato');
    };
    await Promise.all([revalidate('k', fetcher), revalidate('k', fetcher)]);
    expect(calls).toBe(1);
    expect(getResource('k').data).toBe('dato');
  });

  it('un GET que salió antes de guardar no pisa lo guardado', async () => {
    const oldGet = deferred<{desired: number}>();
    const pending = revalidate('product:1', () => oldGet.promise); // el GET del montaje
    mutate('product:1', {desired: 500}); // la respuesta del PATCH
    oldGet.resolve({desired: 600}); // llega el GET de antes
    await pending;
    expect(getResource<{desired: number}>('product:1').data).toEqual({desired: 500});
    expect(getResource('product:1').loading).toBe(false);
  });

  it('invalidar con una petición en vuelo pide otra y se queda con la nueva', async () => {
    const stop = subscribe('products', () => {}); // está en pantalla
    const first = deferred<string>();
    let calls = 0;
    const fetcher = () => {
      calls += 1;
      return calls === 1 ? first.promise : Promise.resolve('nuevo');
    };
    const pending = revalidate('products', fetcher);
    invalidate('products'); // tras un POST
    first.resolve('viejo');
    await pending;
    await flush();
    expect(calls).toBe(2);
    expect(getResource('products').data).toBe('nuevo');
    expect(getResource('products').loading).toBe(false);
    stop();
  });

  it('lo que estaba en vuelo al cerrar sesión no vuelve a llenar la caché', async () => {
    const pending = deferred<string>();
    const request = revalidate('alerts', () => pending.promise);
    clearCache();
    pending.resolve('alertas de la otra cuenta');
    await request;
    expect(getResource('alerts').data).toBeUndefined();
  });

  it('un error viejo tampoco se pinta sobre un dato guardado después', async () => {
    const oldGet = deferred<string>();
    const pending = revalidate('k', () => oldGet.promise.then(() => Promise.reject(new Error('500'))));
    mutate('k', 'guardado');
    oldGet.resolve('');
    await pending.catch(() => undefined);
    expect(getResource('k').error).toBeUndefined();
    expect(getResource('k').data).toBe('guardado');
  });
});
