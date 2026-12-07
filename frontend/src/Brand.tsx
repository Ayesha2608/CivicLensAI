import {Aperture,ArrowUpRight} from 'lucide-react';
export function Brand({dark=false}:{dark?:boolean}){return <a className={'brand '+(dark?'brand-dark':'')} href="#/" aria-label="CivicLens home"><span className="brand-symbol"><Aperture size={24}/></span>CivicLens<span className="brand-ai">AI</span></a>;}
export function Arrow(){return <ArrowUpRight size={19} aria-hidden="true"/>;}
