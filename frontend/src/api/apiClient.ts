import type { ChatResponse, SSEEvent } from '../types';

export interface WorkspaceFile {
  name: string;
  path?: string;
  content?: string;
}

export interface WorkspaceTreeResponse {
  path: string;
  files: WorkspaceFile[];
}

export interface TaskInfo {
  id: string;
  status: string;
  goal: string;
  project_path: string;
  created_at?: string;
  updated_at?: string;
}

class ApiClient {
  private baseUrl: string;
  private token: string;

  constructor(baseUrl: string = '') {
    this.baseUrl = baseUrl;
    const fragmentToken = new URLSearchParams(window.location.hash.slice(1)).get('token');
    this.token = fragmentToken || window.sessionStorage.getItem('codeagent-token') || '';
    if (fragmentToken) {
      window.sessionStorage.setItem('codeagent-token', fragmentToken);
      window.history.replaceState(null, '', window.location.pathname + window.location.search);
    }
  }

  async openWorkspace(path: string): Promise<void> {
    const res = await fetch(`${this.baseUrl}/api/workspace/open-folder`, {
      method: 'POST', headers: { 'Content-Type': 'application/json', 'X-CodeAgent-Token': this.token },
      body: JSON.stringify({ path }),
    });
    if (!res.ok) throw new Error('Unable to open workspace');
  }

  async createTask(prompt: string): Promise<ChatResponse> {
    const res = await fetch(`${this.baseUrl}/api/tasks`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', 'X-CodeAgent-Token': this.token },
      body: JSON.stringify({ prompt, mode: 'autonomous' })
    });
    if (!res.ok) throw new Error('Failed to create task');
    return res.json();
  }

  async cancelTask(taskId: string): Promise<void> {
    const res = await fetch(`${this.baseUrl}/api/tasks/${taskId}/cancel`, {
      method: 'POST', headers: { 'X-CodeAgent-Token': this.token }
    });
    if (!res.ok) throw new Error('Failed to cancel task');
  }

  async getWorkspaceTree(): Promise<WorkspaceTreeResponse> {
    const res = await fetch(`${this.baseUrl}/api/workspace/tree`);
    if (!res.ok) throw new Error('Failed to fetch workspace tree');
    return res.json();
  }

  async listTasks(): Promise<{success: boolean, tasks: TaskInfo[]}> {
    const res = await fetch(`${this.baseUrl}/api/tasks`);
    if (!res.ok) throw new Error('Failed to list tasks');
    return res.json();
  }

  async getTaskEvents(taskId: string): Promise<{success: boolean, events: SSEEvent[]}> {
    const res = await fetch(`${this.baseUrl}/api/tasks/${taskId}/events`);
    if (!res.ok) throw new Error('Failed to fetch task events');
    return res.json();
  }

  async saveFile(filePath: string, content: string): Promise<{success: boolean, path?: string, error?: string}> {
    // Route editor writes through the server's workspace boundary.
    const res = await fetch(`${this.baseUrl}/api/fs/save`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', 'X-CodeAgent-Token': this.token },
      body: JSON.stringify({ filePath, content })
    });
    return res.json();
  }
}

export const apiClient = new ApiClient();
