import React from 'react';
import { describe, expect, it } from 'vitest';
import { render, act } from '@testing-library/react';
import { AppProvider, useApp } from '../AppContext';

let ctxRef: ReturnType<typeof useApp>;

const Probe: React.FC = () => {
  ctxRef = useApp();
  return null;
};

describe('AppContext closed-loop state & RBAC guardrails', () => {
  it('syncs OCR challan commit -> BOM deficit -> Switch deficit & blocks duplicate commit', () => {
    render(
      <AppProvider>
        <Probe />
      </AppProvider>
    );

    expect(ctxRef.state.switchInputs.deficitKg).toBe(1400);

    act(() => {
      ctxRef.dispatch({
        type: 'ADD_LEDGER_ROW',
        payload: {
          challanNo: 'CH-2026-0842',
          supplier: 'Supplier B (Gazipur)',
          poRef: 'PO #409',
          material: 'Combed Cotton Yarn (30s)',
          qty: 1200,
          unit: 'kg',
          totalUsd: 3840,
        },
      });
    });

    // Deficit drops from 1,400 -> 200 kg
    expect(ctxRef.state.switchInputs.deficitKg).toBe(200);
    expect(ctxRef.state.ledgerRows).toHaveLength(1);
    expect(ctxRef.state.auditLog[0].action).toBe('Challan Committed');

    // Duplicate commit with same challanNo is ignored (idempotency guard)
    act(() => {
      ctxRef.dispatch({
        type: 'ADD_LEDGER_ROW',
        payload: {
          challanNo: 'CH-2026-0842',
          supplier: 'Supplier B (Gazipur)',
          poRef: 'PO #409',
          material: 'Combed Cotton Yarn (30s)',
          qty: 1200,
          unit: 'kg',
          totalUsd: 3840,
        },
      });
    });
    expect(ctxRef.state.ledgerRows).toHaveLength(1);
    expect(ctxRef.state.switchInputs.deficitKg).toBe(200);
  });

  it('locks approval drafts after Approved sign-off and binds Buying House to Buyer-EU-07', () => {
    render(
      <AppProvider>
        <Probe />
      </AppProvider>
    );

    act(() => {
      ctxRef.dispatch({ type: 'SET_ROLE', payload: 'Buying House' });
    });
    expect(ctxRef.isBuyingHouse).toBe(true);
    expect(ctxRef.state.buyerScope).toBe('Buyer-EU-07');

    act(() => {
      ctxRef.dispatch({ type: 'SET_ROLE', payload: 'Factory MD' });
      ctxRef.dispatch({
        type: 'UPDATE_APPROVAL_DRAFT',
        payload: { id: 'apr-po', status: 'Approved' },
      });
    });
    const signed = ctxRef.state.approvals.find((a) => a.id === 'apr-po');
    expect(signed?.status).toBe('Approved');
    expect(signed?.lockedAt).toBeTruthy();

    // Attempt to tamper with locked subject must be ignored
    const originalSubject = signed!.subject;
    act(() => {
      ctxRef.dispatch({
        type: 'UPDATE_APPROVAL_DRAFT',
        payload: { id: 'apr-po', subject: 'TAMPERED' },
      });
    });
    expect(ctxRef.state.approvals.find((a) => a.id === 'apr-po')?.subject).toBe(originalSubject);
  });
});
