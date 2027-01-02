import React,{createContext,useContext} from 'react';
import {ru} from './translations';
import {crashRu} from './crashTranslations';
import {atlasRu} from './atlasTranslations';
export type Language='en'|'ru';
export const LanguageContext=createContext<Language>('en');
export function useLanguage(){
 const language=useContext(LanguageContext);
 return {language,t:(text:string)=>language==='ru'?(Object.hasOwn(atlasRu,text)?atlasRu[text]:Object.hasOwn(crashRu,text)?crashRu[text]:Object.hasOwn(ru,text)?ru[text]:text):text};
}
