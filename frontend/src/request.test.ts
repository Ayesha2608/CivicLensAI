import {afterEach,describe,it,expect,vi} from 'vitest';
import {api,request,setSession,hasSession} from './api';
afterEach(()=>{setSession('');vi.unstubAllGlobals();});
describe('request boundary',()=>{
 it('handles an empty logout response',async()=>{vi.stubGlobal('fetch',vi.fn().mockResolvedValue(new Response(null,{status:204})));expect(await api('/auth/logout',{method:'POST'})).toBeUndefined();});
 it('attaches the current session',async()=>{const fetcher=vi.fn().mockResolvedValue(new Response('{}'));vi.stubGlobal('fetch',fetcher);setSession('isolated-test-token');await api('/incidents');expect(fetcher.mock.calls[0][1].headers.get('Authorization')).toBe('Bearer isolated-test-token');});
 it('clears expired sessions and notifies the interface',async()=>{const dispatchEvent=vi.fn();vi.stubGlobal('window',{dispatchEvent});vi.stubGlobal('fetch',vi.fn().mockResolvedValue(new Response('{"detail":"Expired"}',{status:401})));setSession('isolated-test-token');await expect(api('/auth/me')).rejects.toThrow('Expired');expect(hasSession()).toBe(false);expect(dispatchEvent).toHaveBeenCalledOnce();});
 it('preserves cancellation rather than reporting a connection error',async()=>{const error=new DOMException('Cancelled','AbortError');vi.stubGlobal('fetch',vi.fn().mockRejectedValue(error));await expect(request('/incidents')).rejects.toBe(error);});
 it('explains network failures',async()=>{vi.stubGlobal('fetch',vi.fn().mockRejectedValue(new TypeError('Failed to fetch')));await expect(api('/incidents')).rejects.toThrow('Cannot reach CivicLens');});
});
