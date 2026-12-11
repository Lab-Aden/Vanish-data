// Small JNI bridge from the Vanish app to Mozilla's Bergamot translator (MPL-2.0).
// This file: MIT licensed, (c) Lab-Aden.
#include <jni.h>

#include <memory>
#include <mutex>
#include <string>
#include <vector>

#include "translator/parser.h"
#include "translator/response_options.h"
#include "translator/service.h"

using namespace marian::bergamot;

namespace {
std::mutex lock;
std::unique_ptr<BlockingService> service;

BlockingService &svc() {
  if (!service) {
    BlockingService::Config cfg;
    cfg.cacheSize = 0;
    cfg.logger.level = "off";
    service = std::make_unique<BlockingService>(cfg);
  }
  return *service;
}

std::string str(JNIEnv *env, jstring s) {
  const char *c = env->GetStringUTFChars(s, nullptr);
  std::string out(c);
  env->ReleaseStringUTFChars(s, c);
  return out;
}

void fail(JNIEnv *env, const std::string &msg) {
  env->ThrowNew(env->FindClass("java/lang/RuntimeException"), msg.c_str());
}

using ModelPtr = std::shared_ptr<TranslationModel>;
}  // namespace

extern "C" {

JNIEXPORT jlong JNICALL Java_expo_modules_vanishtranslate_Bergamot_load(JNIEnv *env, jclass, jstring yaml) {
  try {
    std::lock_guard<std::mutex> g(lock);
    svc();
    auto options = parseOptionsFromString(str(env, yaml), /*validate=*/false);
    auto *p = new ModelPtr(std::make_shared<TranslationModel>(options));
    return reinterpret_cast<jlong>(p);
  } catch (const std::exception &e) {
    fail(env, std::string("load: ") + e.what());
  }
  return 0;
}

JNIEXPORT void JNICALL Java_expo_modules_vanishtranslate_Bergamot_free(JNIEnv *, jclass, jlong h) {
  std::lock_guard<std::mutex> g(lock);
  delete reinterpret_cast<ModelPtr *>(h);
}

JNIEXPORT jstring JNICALL Java_expo_modules_vanishtranslate_Bergamot_translate(JNIEnv *env, jclass, jlong first,
                                                                                jlong second, jstring text,
                                                                                jboolean html) {
  try {
    std::lock_guard<std::mutex> g(lock);
    std::vector<std::string> in{str(env, text)};
    ResponseOptions o;
    o.HTML = html;
    std::vector<ResponseOptions> opts{o};
    std::vector<Response> out;
    if (second)
      out = svc().pivotMultiple(*reinterpret_cast<ModelPtr *>(first), *reinterpret_cast<ModelPtr *>(second),
                                std::move(in), opts);
    else
      out = svc().translateMultiple(*reinterpret_cast<ModelPtr *>(first), std::move(in), opts);
    return env->NewStringUTF(out.at(0).target.text.c_str());
  } catch (const std::exception &e) {
    fail(env, std::string("translate: ") + e.what());
  }
  return nullptr;
}

}  // extern "C"
