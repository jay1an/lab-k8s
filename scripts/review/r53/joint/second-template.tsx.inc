it("同名环境选择第二个模板仍然准确跳转",async()=>{
  const first=cpuImages[0]!;
  const second={...first,template_slug:"lab-cpu-other",template_version_id:"9914dd6c-0317-4dff-b499-7da3c4c962b9",label:"CPU 第二模板",default:false};
  installApi({listWorkspaceImages:vi.fn(async()=>({items:[first,second]}))});
  render(<App/>);
  const option=await screen.findByRole("option",{name:"CPU 第二模板"});
  const box=screen.getByRole("combobox") as HTMLSelectElement;
  box.selectedIndex=(option as HTMLOptionElement).index;
  fireEvent.change(box);
  expect(screen.getByRole("link",{name:"在 Coder 中创建"})).toHaveAttribute("href","/templates/lab-cpu-other/workspace?param.environment=cpu-dev-diagnostics-r26");
})
