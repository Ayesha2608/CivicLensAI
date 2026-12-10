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
 it('shows staff their work without admin creation or intelligence controls',()=>{
  const staff={...user,role:'staff'} as const;
  const html=renderToStaticMarkup(<Workspace user={staff} route="/app/maintenance?incident=fixture" onLogout={vi.fn()}/>);
  expect(html).toContain('My work orders');
  expect(html).not.toContain('Create a work order');
  expect(html).not.toContain('href="#/app/intelligence"');
  expect(renderToStaticMarkup(<Workspace user={staff} route="/app/intelligence" onLogout={vi.fn()}/>)).toContain('You do not have access');
 });
 it('keeps work creation and staff support available to admins',()=>{
  const admin={...user,role:'admin'} as const;
  expect(renderToStaticMarkup(<Workspace user={admin} route="/app/maintenance?incident=fixture" onLogout={vi.fn()}/>)).toContain('Create a work order');
  expect(renderToStaticMarkup(<Workspace user={admin} route="/app/administration" onLogout={vi.fn()}/>)).toContain('Staff support requests');
 });
 it('requires explicit unchecked processing consent',()=>{const html=renderToStaticMarkup(<Consent/>);expect(html).toContain('required');expect(html).not.toContain('checked');});
 it('makes structured provider failures actionable',()=>{expect(errorMessage({detail:{code:'provider_failure',run_id:'run-123'}})).toContain('run-123');expect(errorMessage({detail:{code:'provider_failure'}})).toContain('AI could not complete this request');});
 it('turns AI rate limits into a useful wait time',()=>{
  expect(errorMessage({detail:{code:'rate_limited',retry_after_seconds:799}})).toContain('about 14 minutes');
 });
});
