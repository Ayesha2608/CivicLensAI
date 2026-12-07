import {describe,it,expect} from 'vitest';
import {encodeWav} from './VoiceRecorder';
describe('voice PCM encoding',()=>{
 it('writes a mono PCM header with a bounded sample range',()=>{const bytes=encodeWav(new Float32Array([-2,-1,0,1,2]));const view=new DataView(bytes);expect(new TextDecoder().decode(bytes.slice(0,4))).toBe('RIFF');expect(view.getUint32(24,true)).toBe(16000);expect(view.getUint16(22,true)).toBe(1);expect(view.getUint32(40,true)).toBe(10);expect(view.getInt16(44,true)).toBe(-32768);expect(view.getInt16(52,true)).toBe(32767);});
});
