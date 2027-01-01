import React,{createContext,useContext} from 'react';
import {ru} from './translations';
export type Language='en'|'ru';
export const LanguageContext=createContext<Language>('en');
export function useLanguage(){
 const language=useContext(LanguageContext);
 return {language,t:(text:string)=>language==='ru'?(Object.hasOwn(ru,text)?ru[text]:text):text};
}
