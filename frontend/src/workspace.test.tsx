import {describe,it,expect,vi} from 'vitest';
import {renderToStaticMarkup} from 'react-dom/server';
import Workspace from './Workspace';
import {User,errorMessage} from './api';
import {Consent} from './OperationUI';
const user:User={id:'test-id',username:'isolated-user',role:'citizen',created_at:'2026-01-01T00:00:00Z'};
describe('workspace permissions and processing consent',()=>{
 it('shows different assistant launchers for citizens and staff',()=>{
  expect(renderToStaticMarkup(<Workspace user={user} route="/app" onLogout={vi.fn()}/>)).toContain('Report updates');
  expect(renderToStaticMarkup(<Workspace user={{...user,role:'staff'}} route="/app" onLogout={vi.fn()}/>)).toContain('Work reminders');
 });
 it('does not expose operational navigation to citizens',()=>{const html=renderToStaticMarkup(<Workspace user={user} route="/app" onLogout={vi.fn()}/>);expect(html).not.toContain('href="#/app/maintenance"');expect(html).not.toContain('href="#/app/administration"');});
 it('blocks a citizen visiting a staff route directly',()=>{const html=renderToStaticMarkup(<Workspace user={user} route="/app/maintenance" onLogout={vi.fn()}/>);expect(html).toContain('You do not have access');expect(html).not.toContain('Plan maintenance');});
 it('blocks staff from the administrator screen',()=>{const html=renderToStaticMarkup(<Workspace user={{...user,role:'staff'}} route="/app/administration" onLogout={vi.fn()}/>);expect(html).toContain('You do not have access');expect(html).not.toContain('System readiness');});
 it('requires explicit unchecked processing consent',()=>{const html=renderToStaticMarkup(<Consent/>);expect(html).toContain('required');expect(html).not.toContain('checked');});
 it('makes structured provider failures actionable',()=>{expect(errorMessage({detail:{code:'provider_failure',run_id:'run-123'}})).toContain('run-123');expect(errorMessage({detail:{code:'provider_failure'}})).toContain('AI could not complete this request');});
 it('turns AI rate limits into a useful wait time',()=>{
  expect(errorMessage({detail:{code:'rate_limited',retry_after_seconds:799}})).toContain('about 14 minutes');
 });
});
