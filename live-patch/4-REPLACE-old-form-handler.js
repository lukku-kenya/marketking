// Delete the old block starting with: document.getElementById("intakeForm").addEventListener("submit"
// (it ends just before your slider code) and put THIS in its place. Falls back to email if the backend is down.
document.getElementById("intakeForm").addEventListener("submit",function(e){
 e.preventDefault();var v=function(i){return document.getElementById(i).value};
 var st=document.getElementById("formStatus"),btn=e.target.querySelector('button[type=submit]');
 var payload={name:v("client_name"),email:v("client_email"),company:v("company_name"),service:v("service_type"),scope:v("project_scope"),website:""};
 function viaEmail(){var b="Name: "+payload.name+"\nEmail: "+payload.email+"\nCompany: "+payload.company+"\nService: "+payload.service+"\n\nScope:\n"+payload.scope;
  location.href="mailto:agency@marketking.co.ke?subject="+encodeURIComponent("Project brief: "+payload.company)+"&body="+encodeURIComponent(b);
  st.textContent="Your email app should now open with the brief filled in. Press send to deliver it. No email app? Message us on WhatsApp instead.";st.classList.remove("hidden")}
 btn.disabled=true;
 fetch(MK_API+"/api/brief",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(payload)})
 .then(function(r){if(!r.ok)throw new Error(r.status);e.target.reset();st.textContent="Thank you. We received your brief and will reply within one working day.";if(window.mkConfetti)mkConfetti();st.classList.remove("hidden")})
 .catch(viaEmail).finally(function(){btn.disabled=false});
});
