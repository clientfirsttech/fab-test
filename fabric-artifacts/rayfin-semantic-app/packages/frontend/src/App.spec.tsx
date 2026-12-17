import { fireEvent, render, screen } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';

const executeQuery = vi.hoisted(() => vi.fn());
vi.mock('@/lib/rayfin-client', () => ({
  getRayfinClient: async () => ({
    connectors: { 'samplemodel-pqlassert': { executeQuery } },
  }),
}));

import App from '@/App';

const success = (names: string[], rows: unknown[][]) => ({
  status: 'success',
  table: { columns: names.map((name) => ({ name, dataType: 'String' })), rows },
});

function answer({ query }: { query: string }) {
  if (query.includes('AlignmentDim')) {
    return success(
      ['AlignmentDim[Alignment]', '[Characters]'],
      [
        ['Bad', 60],
        ['Good', 30],
        ['Not Available', 10],
      ]
    );
  }
  if (query.includes('EyeColorDim')) {
    return success(
      ['EyeColorDim[Eye Color]', '[Characters]'],
      [
        ['Blue', 75],
        ['Not Available', 25],
      ]
    );
  }
  return success(['[Characters]'], [[1234]]);
}

describe('App', () => {
  beforeEach(() => {
    executeQuery.mockReset();
  });

  it('shows what the connector returned', async () => {
    executeQuery.mockImplementation(async (input) => answer(input));
    render(<App />);

    expect(await screen.findByText('1,234')).toBeInTheDocument();
    expect(
      await screen.findByRole('row', { name: /Bad.*60.*60%/ })
    ).toBeInTheDocument();
    expect(
      await screen.findByRole('row', { name: /Blue.*75.*75%/ })
    ).toBeInTheDocument();
    expect(
      screen.getByText(/^25 characters \(25%\) have no recorded value/)
    ).toBeInTheDocument();
    expect(executeQuery).toHaveBeenCalledTimes(3);
  });

  it('shows an error without provider details, then recovers on retry', async () => {
    executeQuery.mockRejectedValue(new Error('secret-internal-detail'));
    render(<App />);

    expect(await screen.findAllByRole('alert')).toHaveLength(3);
    expect(document.body).not.toHaveTextContent('secret-internal-detail');

    executeQuery.mockImplementation(async (input) => answer(input));
    fireEvent.click(screen.getAllByRole('button', { name: 'Try again' })[0]);
    expect(await screen.findByText('1,234')).toBeInTheDocument();
  });
});
