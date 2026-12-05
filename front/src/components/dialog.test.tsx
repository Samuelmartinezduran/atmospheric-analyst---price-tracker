import {act, render} from '@testing-library/react';
import {useState} from 'react';
import {describe, expect, it, vi} from 'vitest';
import {Dialog} from './dialog';

// jsdom no implementa showModal/close: lo justo para que el <dialog> abra, cierre y avise.
HTMLDialogElement.prototype.showModal ??= function (this: HTMLDialogElement) {
  this.setAttribute('open', '');
};
HTMLDialogElement.prototype.close ??= function (this: HTMLDialogElement) {
  if (!this.hasAttribute('open')) return;
  this.removeAttribute('open');
  this.dispatchEvent(new Event('close'));
};

function Harness({onClose}: {onClose: () => void}) {
  const [open, setOpen] = useState(true);
  return (
    <>
      <button type="button" onClick={() => setOpen(true)}>
        Abrir
      </button>
      <Dialog
        open={open}
        busy
        title="Editar objetivo"
        onClose={() => {
          onClose();
          setOpen(false);
        }}
      >
        <button type="button" onClick={() => setOpen(false)}>
          Cerrar
        </button>
      </Dialog>
    </>
  );
}

describe('diálogo', () => {
  it('si el navegador lo cierra por su cuenta, el padre se entera y se puede reabrir', () => {
    const onClose = vi.fn();
    const {container, getByText} = render(<Harness onClose={onClose} />);
    const dialog = container.querySelector('dialog')!;
    expect(dialog.open).toBe(true);

    act(() => dialog.close()); // segunda Escape en Chrome: cierra aunque esté ocupado
    expect(onClose).toHaveBeenCalledTimes(1);

    act(() => getByText('Abrir').click());
    expect(dialog.open).toBe(true);
  });

  it('cuando lo cierra el padre no le vuelve a avisar', () => {
    const onClose = vi.fn();
    const {container, getByText} = render(<Harness onClose={onClose} />);
    act(() => getByText('Cerrar').click());
    expect(container.querySelector('dialog')!.open).toBe(false);
    expect(onClose).not.toHaveBeenCalled();
  });
});
