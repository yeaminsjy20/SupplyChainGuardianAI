import React from 'react';
import { describe, expect, it } from 'vitest';
import { render, screen, fireEvent } from '@testing-library/react';
import { AppProvider, useApp } from '../../../context/AppContext';
import { AdjustStockModal } from '../AdjustStockModal';

const Harness: React.FC = () => {
  const { state, dispatch } = useApp();
  const yarn = (state.bomByPo['PO #409'] ?? [])[0];
  return (
    <div>
      <span data-testid="onhand">{yarn?.onHand}</span>
      <span data-testid="pending">{state.pendingStockAdjustments.length}</span>
      <span data-testid="role">{state.role}</span>
      <button type="button" onClick={() => dispatch({ type: 'SET_ROLE', payload: 'Factory MD' })}>
        become-md
      </button>
      <AdjustStockModal
        open={true}
        onClose={() => {}}
        poNumber="PO #409"
        item={{
          id: yarn.id,
          material: yarn.material,
          unit: yarn.unit,
          required: 2200,
          onHand: yarn.onHand,
          allocated: yarn.allocated,
          inventoryRev: yarn.inventoryRev ?? 0,
          isYarn: true,
        }}
      />
    </div>
  );
};

describe('AdjustStockModal & maker-checker policy', () => {
  it('auto-posts small increase (<= 110 kg) for Merchandiser', () => {
    render(
      <AppProvider>
        <Harness />
      </AppProvider>,
    );
    expect(screen.getByText('Auto-posts immediately')).toBeTruthy();
    fireEvent.change(screen.getByLabelText(/Audit Note/i), {
      target: { value: 'Night shift physical recount verified' },
    });
    fireEvent.click(screen.getByRole('button', { name: /Apply Stock Adjustment/i }));
    expect(screen.getByTestId('onhand').textContent).toBe('1500');
    expect(screen.getByTestId('pending').textContent).toBe('0');
  });

  it('queues large increase (+500 kg) for Factory MD approval without changing stock', () => {
    render(
      <AppProvider>
        <Harness />
      </AppProvider>,
    );
    fireEvent.change(screen.getByLabelText(/Quantity/i), { target: { value: '500' } });
    expect(screen.getByText('Needs MD approval')).toBeTruthy();
    fireEvent.change(screen.getByLabelText(/Audit Note/i), {
      target: { value: 'Found extra yarn pallet in Store B' },
    });
    fireEvent.click(screen.getByRole('button', { name: /Submit for MD Approval/i }));
    expect(screen.getByTestId('onhand').textContent).toBe('1400');
    expect(screen.getByTestId('pending').textContent).toBe('1');
  });

  it('blocks drop below allocated quantity', () => {
    render(
      <AppProvider>
        <Harness />
      </AppProvider>,
    );
    fireEvent.click(screen.getByRole('button', { name: /Set Counted/i }));
    fireEvent.change(screen.getByLabelText(/Counted On-Hand/i), { target: { value: '500' } });
    expect(screen.getByText(/Cannot drop below allocated stock/i)).toBeTruthy();
    const submitBtn = screen.getByRole('button', { name: /Submit for MD Approval|Apply Stock Adjustment/i }) as HTMLButtonElement;
    expect(submitBtn.disabled).toBe(true);
  });
});
