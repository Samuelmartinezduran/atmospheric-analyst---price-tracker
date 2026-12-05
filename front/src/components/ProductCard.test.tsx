import {render, screen} from '@testing-library/react';
import {describe, expect, it} from 'vitest';
import type {Product} from '../api/types';
import {ProductCard} from './ProductCard';

const soldOut: Product = {
  id: 7,
  url: 'https://www.pccomponentes.com/una-grafica',
  store: 'pccomponentes',
  title: 'Tarjeta gráfica de prueba',
  image_url: null,
  desired_price: 600,
  // Lecturas 659, 649 y luego sin stock: el backend conserva 649 como last_price.
  last_price: 649,
  previous_price: 659,
  currency: 'EUR',
  last_status: 'unavailable',
  last_error: 'Sin stock o sin precio visible.',
  last_checked_at: '2026-12-01T10:00:00Z',
  is_below_target: false,
  stats: {lowest_price: 649, lowest_price_at: '2026-11-30T10:00:00Z', highest_price: 659, avg_price_30d: 654, checks_count: 2},
  spark: [
    ['2026-11-29T10:00:00Z', 659],
    ['2026-11-30T10:00:00Z', 649],
  ],
  created_at: '2026-11-29T10:00:00Z',
  updated_at: '2026-12-01T10:00:00Z',
};

describe('tarjeta de producto', () => {
  it('sin stock enseña el último precio visto, no el penúltimo', () => {
    render(<ProductCard product={soldOut} checking={false} onCheck={() => undefined} />);
    expect(screen.getByText('Sin stock')).toBeInTheDocument();
    const line = screen.getByText(/último precio/);
    expect(line.textContent).toMatch(/649,00/);
    expect(line.textContent).not.toMatch(/659,00/);
  });
});

describe('foto de producto', () => {
  it('si una foto falla y el hueco pasa a otro producto, se intenta la nueva', async () => {
    const {fireEvent} = await import('@testing-library/react');
    const {ProductPhoto} = await import('./ProductPhoto');
    const {container, rerender} = render(<ProductPhoto src="https://img.example/a.jpg" title="Uno" width={56} height={56} />);
    fireEvent.error(container.querySelector('img')!);
    expect(container.querySelector('img')).toBeNull(); // dibujo de respaldo

    rerender(<ProductPhoto src="https://img.example/b.jpg" title="Dos" width={56} height={56} />);
    expect(container.querySelector('img')?.getAttribute('src')).toBe('https://img.example/b.jpg');
  });
});
