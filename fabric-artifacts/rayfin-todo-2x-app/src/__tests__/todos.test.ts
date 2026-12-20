import { browserSession } from '@microsoft/rayfin-auth';
import { RayfinClient } from '@microsoft/rayfin-client';
import { dataService } from '@microsoft/rayfin-data';
import { functionsService } from '@microsoft/rayfin-functions';
import { describe, expect, it, vi, beforeEach, afterEach } from 'vitest';

vi.mock('@/services/rayfinClient', () => ({
  isLocalBackend: vi.fn(() => true),
  getRayfinClient: vi.fn(),
}));

import type { TodoAppSchema } from '../../rayfin/data/schema';

import { getRayfinClient, isLocalBackend } from '@/services/rayfinClient';
import { createTodo, deleteTodo, getTodos, updateTodo } from '@/services/todos';

afterEach(() => {
  vi.unstubAllGlobals();
  vi.mocked(isLocalBackend).mockReturnValue(true);
});

describe('todos service (in-memory mode)', () => {
  beforeEach(async () => {
    // Drain any in-memory state left over from a previous test.
    for (const todo of await getTodos()) {
      await deleteTodo(todo.id);
    }
  });

  it('creates, lists, updates, and deletes todos', async () => {
    expect(await getTodos()).toEqual([]);

    const created = await createTodo('write tests');
    expect(created.title).toBe('write tests');
    expect(created.isCompleted).toBe(false);

    const list = await getTodos();
    expect(list).toHaveLength(1);
    expect(list[0]?.id).toBe(created.id);

    const updated = await updateTodo(created.id, { isCompleted: true });
    expect(updated).toBeUndefined();
    expect((await getTodos())[0]?.isCompleted).toBe(true);

    await deleteTodo(created.id);
    expect(await getTodos()).toEqual([]);
  });

  it('preserves the not-found update error', async () => {
    await expect(updateTodo('missing', { title: 'No row' })).rejects.toThrow(
      'Todo not found'
    );
  });
});

describe('todos service (remote mode with the real SDK)', () => {
  const fetch = vi.fn<typeof globalThis.fetch>();
  let client: ReturnType<typeof getRayfinClient>;

  afterEach(() => {
    client.dispose();
  });

  beforeEach(() => {
    fetch.mockReset();
    vi.stubGlobal('fetch', fetch);
    vi.mocked(isLocalBackend).mockReturnValue(false);
    client = RayfinClient.create({
      baseUrl: 'https://example.test',
      publishableKey: 'test-key',
      auth: browserSession({
        storage: false,
        autoRefreshToken: false,
        multiTabSync: false,
      }),
      services: {
        data: dataService<TodoAppSchema>(),
        functions: functionsService(),
      },
    });
    vi.mocked(getRayfinClient).mockReturnValue(client);
  });

  it('updates without pretending an id-only response is a complete Todo or hydrating again', async () => {
    fetch.mockResolvedValue(
      new Response(
        JSON.stringify({
          data: { updateTodo: { id: 'todo-1', isCompleted: true } },
        }),
        { status: 200, headers: { 'Content-Type': 'application/json' } }
      )
    );
    expect(await updateTodo('todo-1', { isCompleted: true })).toBeUndefined();
    expect(fetch).toHaveBeenCalledTimes(1);
    const options = fetch.mock.calls[0]?.[1] as RequestInit;
    const body = JSON.parse(options.body as string) as { query: string };
    expect(body.query).toContain('updateTodo');
    expect(body.query).toContain('isCompleted: true');
    expect(body.query).not.toContain('todo_by_pk');
  });

  it('propagates backend mutation errors without a hydration request', async () => {
    fetch.mockResolvedValue(
      new Response(
        JSON.stringify({
          errors: [{ message: 'Update denied' }],
        }),
        { status: 200, headers: { 'Content-Type': 'application/json' } }
      )
    );
    await expect(updateTodo('todo-1', { title: 'New title' })).rejects.toThrow(
      'Update denied'
    );
    expect(fetch).toHaveBeenCalledTimes(1);
  });
});
