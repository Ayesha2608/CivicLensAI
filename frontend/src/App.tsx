import {lazy,Suspense,useEffect,useState} from 'react';
import {api,hasSession,setSession,User} from './api';
const Landing=lazy(()=>import('./Landing'));
const Auth=lazy(()=>import('./Auth'));
const Workspace=lazy(()=>import('./Workspace'));
export default function App(){
 const [route,setRoute]=useState(()=>window.location.hash.slice(1)||'/'),[user,setUser]=useState<User|null>(null),[checking,setChecking]=useState(hasSession),[notice,setNotice]=useState(''),[restoreError,setRestoreError]=useState(''),[retry,setRetry]=useState(0);
 useEffect(()=>{const navigate=()=>{setRoute(window.location.hash.slice(1)||'/');window.scrollTo(0,0);};const expired=()=>{setUser(null);setNotice('Your session has expired. Please sign in again.');window.location.hash='/login';};window.addEventListener('hashchange',navigate);window.addEventListener('civic-session-expired',expired);return()=>{window.removeEventListener('hashchange',navigate);window.removeEventListener('civic-session-expired',expired);};},[]);
 useEffect(()=>{if(!hasSession()){setChecking(false);return;}const abort=new AbortController();setChecking(true);setRestoreError('');api<User>('/auth/me',{signal:abort.signal}).then(setUser).catch(e=>{if(e.name!=='AbortError'&&hasSession())setRestoreError(e.message);}).finally(()=>{if(!abort.signal.aborted)setChecking(false);});return()=>abort.abort();},[retry]);
 useEffect(()=>{document.title=route==='/ '||route==='/'?'CivicLens — A clearer view of city care':route.startsWith('/app')?'Workspace · CivicLens':route==='/register'?'Create account · CivicLens':'Sign in · CivicLens';},[route]);
 async function logout(){await api('/auth/logout',{method:'POST'});setSession('');setUser(null);setNotice('You have been signed out.');window.location.hash='/login';}
 function login(u:User){setUser(u);setNotice('');window.location.hash='/app';}
 const inviteToken=route.startsWith('/staff-invite/')?route.slice('/staff-invite/'.length):undefined;
 if(route.startsWith('/app')&&checking)return <div className="boot-state" role="status">Opening your workspace…</div>;
 if(route.startsWith('/app')&&restoreError)return <div className="boot-state"><h1>Let’s reconnect.</h1><p>{restoreError}</p><button className="button button-ink" onClick={()=>setRetry(v=>v+1)}>Retry connection</button><a href="#/">Back home</a></div>;
 return <Suspense fallback={<div className="boot-state" role="status">Bringing your city into focus…</div>}>{route.startsWith('/app')?(user?<Workspace user={user} route={route} onLogout={logout}/>:<Auth register={false} onLogin={login} notice={notice||'Sign in to open your workspace.'}/>):route==='/login'||route==='/register'||route==='/staff-login'||inviteToken!==undefined?(user?<div className="boot-state"><h1>You’re signed in.</h1>{inviteToken!==undefined&&<p>Sign out and reopen your invitation link to set up the staff account.</p>}<a className="button button-ink" href="#/app">Open workspace</a>{inviteToken!==undefined&&<button className="button button-outline" onClick={()=>void logout()}>Sign out</button>}<a href="#/">Back home</a></div>:<Auth key={route} register={route==='/register'} staff={route==='/staff-login'} inviteToken={inviteToken} onLogin={login} notice={notice}/>):<Landing/>}</Suspense>;
}
